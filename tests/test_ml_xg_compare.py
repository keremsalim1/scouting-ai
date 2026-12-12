"""Day 18 — scoring a model next to OpenPlay's own xG.

Two disciplines this module enforces:

* **Two denominators, both printed.** OpenPlay has no `xg` on 56 test shots, so
  scoring our model on 28 016 rows and OpenPlay on 27 960 under one "n" would
  be a silent lie. `comparable_subset` returns the intersection and reports
  what it dropped.
* **A thin slice is declared insufficient, not reported.** Sixteen `shot_zone`
  levels across 28 016 shots puts some levels in the tens. This project
  refuses to report under a threshold everywhere else (900 minutes, n < 20 ->
  `insufficient`), so a difference analysis must not quietly break that rule.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from football_ai.ml.xg.compare import (
    MIN_SLICE_N,
    SLICE_DIMENSIONS,
    comparable_subset,
    score_model,
    slice_differences,
)


def test_comparable_subset_drops_null_xg_and_reports_it(synthetic_shots: pd.DataFrame) -> None:
    p = np.full(len(synthetic_shots), 0.1)
    y, ours, theirs, info = comparable_subset(synthetic_shots, p)
    assert info.n_dropped_null_xg == int(synthetic_shots["xg"].isna().sum())
    assert len(y) == len(ours) == len(theirs) == info.n_scored
    assert not np.isnan(theirs).any()


def test_comparable_subset_keeps_rows_aligned(synthetic_shots: pd.DataFrame) -> None:
    # The model's prediction and OpenPlay's xg must describe the same shot.
    p = np.arange(len(synthetic_shots), dtype=float) / len(synthetic_shots)
    _, ours, theirs, _ = comparable_subset(synthetic_shots, p)
    keep = synthetic_shots["xg"].notna().to_numpy()
    assert np.allclose(ours, p[keep])
    assert np.allclose(theirs, synthetic_shots.loc[keep, "xg"].to_numpy(dtype=float))


def test_model_score_carries_its_own_n_and_calibration_flag() -> None:
    y = np.array([0, 1, 0, 1])
    p = np.array([0.2, 0.8, 0.3, 0.7])
    score = score_model(
        "ours", y, p, edges=None, calibrated=False, calibrator_method=None, n_resamples=20
    )
    assert score.n == 4
    assert score.actual_goals == 2
    assert score.predicted_goals == pytest.approx(2.0)
    assert score.calibrated is False
    assert score.calibrator_method is None


def test_model_score_records_the_calibrator_that_produced_it() -> None:
    # Five production fits share one run; a run-level method string could not
    # say which number is pre- and which is post-correction.
    y = np.array([0, 1, 0, 1])
    p = np.array([0.2, 0.8, 0.3, 0.7])
    score = score_model(
        "ours", y, p, edges=None, calibrated=True, calibrator_method="isotonic", n_resamples=20
    )
    assert score.calibrated is True
    assert score.calibrator_method == "isotonic"


def test_model_score_has_an_interval_for_every_headline_metric() -> None:
    y = np.array([0, 1] * 50)
    p = np.linspace(0.05, 0.95, 100)
    score = score_model(
        "ours", y, p, edges=None, calibrated=False, calibrator_method=None, n_resamples=20
    )
    for interval in (score.log_loss_ci, score.brier_ci, score.ece_ci):
        assert interval.low <= interval.point <= interval.high


def test_model_score_point_estimates_match_their_intervals() -> None:
    y = np.array([0, 1] * 50)
    p = np.linspace(0.05, 0.95, 100)
    score = score_model(
        "ours", y, p, edges=None, calibrated=False, calibrator_method=None, n_resamples=20
    )
    assert score.log_loss == pytest.approx(score.log_loss_ci.point)
    assert score.brier == pytest.approx(score.brier_ci.point)
    assert score.ece == pytest.approx(score.ece_ci.point)


def test_slice_differences_cover_every_dimension(synthetic_shots: pd.DataFrame) -> None:
    diffs = slice_differences(synthetic_shots, np.full(len(synthetic_shots), 0.1))
    assert {d.dimension for d in diffs} == set(SLICE_DIMENSIONS)


def test_slice_counts_sum_to_the_input_per_dimension(synthetic_shots: pd.DataFrame) -> None:
    diffs = slice_differences(synthetic_shots, np.full(len(synthetic_shots), 0.1))
    for dimension in SLICE_DIMENSIONS:
        total = sum(d.n for d in diffs if d.dimension == dimension)
        assert total == len(synthetic_shots)


def test_decile_and_comp_are_slice_dimensions() -> None:
    # `openplay_decile` is the breakdown spec 7 names: it locates *where* the
    # summed-goal totals diverge. `season` was tried and removed -- the test set
    # is a single season, so it produced a literal one-row table.
    assert "openplay_decile" in SLICE_DIMENSIONS
    assert "comp" in SLICE_DIMENSIONS
    assert "season" not in SLICE_DIMENSIONS


def test_thin_slices_are_declared_insufficient(synthetic_shots: pd.DataFrame) -> None:
    diffs = slice_differences(synthetic_shots, np.full(len(synthetic_shots), 0.1))
    for diff in diffs:
        expected = "reported" if diff.n >= MIN_SLICE_N else "insufficient"
        assert diff.scope == expected


def test_insufficient_slice_still_carries_its_count(synthetic_shots: pd.DataFrame) -> None:
    # Declaring a slice insufficient must not hide how thin it was.
    frame = synthetic_shots.copy()
    frame.loc[frame.index[0], "body_part"] = "Other Body Part"
    diffs = slice_differences(frame, np.full(len(frame), 0.1), dimensions=("body_part",))
    assert all(d.n > 0 for d in diffs)


def test_slice_reports_both_models_and_the_outcome(synthetic_shots: pd.DataFrame) -> None:
    diffs = slice_differences(
        synthetic_shots, np.full(len(synthetic_shots), 0.25), dimensions=("comp",)
    )
    only = diffs[0]
    assert only.mean_ours == pytest.approx(0.25)
    assert 0.0 <= only.observed_rate <= 1.0
    assert only.mean_openplay > 0.0
