"""Day 18 — scoring: sklearn primitives, ECE, bootstrap intervals, calibrator.

Calibration is this day's headline criterion, so two measured traps are pinned
here rather than discovered at runtime:

* `sklearn.metrics.log_loss` raises `ValueError: y_true contains only one
  label` unless `labels=[0, 1]` is passed. Bootstrap resampling of a
  9.7%-positive set produces all-negative resamples, so this is certain.
* A constant prediction vector collapses quantile binning from ten bins to
  one, silently. `fit_baseline_rate` emits exactly that, so a report printing
  the requested bin count would be printing a false field.
"""

from __future__ import annotations

import numpy as np
import pytest
from sklearn.metrics import log_loss as sk_log_loss

from football_ai.ml.xg.scoring import (
    bin_edges,
    bootstrap_interval,
    brier,
    calibration_table,
    choose_calibrator,
    fit_calibrator,
    log_loss_score,
)


def test_log_loss_and_brier_delegate_to_sklearn() -> None:
    y = np.array([1, 0, 0, 0])
    p = np.full(4, 0.25)
    assert brier(y, p) == pytest.approx(0.1875)
    assert log_loss_score(y, p) == pytest.approx(sk_log_loss(y, p, labels=[0, 1]))


def test_single_class_target_does_not_raise() -> None:
    # Measured: sklearn raises without labels=[0,1]; with it, returns 0.10536.
    assert log_loss_score(np.zeros(5, dtype=int), np.full(5, 0.1)) == pytest.approx(
        0.10536, abs=1e-5
    )


def test_confident_and_wrong_is_finite() -> None:
    # sklearn already clips: measured 36.04 for an exact-and-wrong 0/1.
    assert np.isfinite(log_loss_score(np.array([1]), np.array([0.0])))


def test_perfect_prediction_scores_near_zero() -> None:
    y = np.array([0, 1, 1, 0])
    p = np.array([0.0, 1.0, 1.0, 0.0])
    assert brier(y, p) == pytest.approx(0.0)
    assert log_loss_score(y, p) < 1e-10


def test_effective_bin_count_is_reported_not_assumed() -> None:
    y = np.array([0, 1, 0, 0, 1, 0, 0, 0, 0, 0])
    table = calibration_table(y, np.full(10, 0.0968), n_bins=10)
    assert table.n_bins_requested == 10
    assert table.n_bins_effective == 1
    assert len(table.bins) == 1


def test_ece_is_zero_for_a_perfectly_calibrated_set() -> None:
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 40_000)
    y = (rng.uniform(size=p.size) < p).astype(int)
    assert calibration_table(y, p).ece < 0.01


def test_ece_detects_a_known_miscalibration() -> None:
    rng = np.random.default_rng(0)
    p = np.full(10_000, 0.5)
    y = (rng.uniform(size=p.size) < 0.2).astype(int)
    assert calibration_table(y, p).ece == pytest.approx(0.3, abs=0.02)


def test_shared_edges_make_two_models_comparable() -> None:
    # Each model getting its own quantile edges would measure them with
    # different rulers, which is exactly what a comparison must not do.
    rng = np.random.default_rng(0)
    y = (rng.uniform(size=5_000) < 0.1).astype(int)
    sharp = rng.uniform(0, 0.4, 5_000)
    blunt = rng.uniform(0, 0.9, 5_000)
    edges = bin_edges(sharp, n_bins=5, strategy="quantile")
    first = calibration_table(y, sharp, edges=edges)
    second = calibration_table(y, blunt, edges=edges)
    assert [b.lower for b in first.bins] == [b.lower for b in second.bins]
    assert first.shared_edges and second.shared_edges


def test_table_without_shared_edges_says_so() -> None:
    y = np.array([0, 1, 0, 1])
    assert not calibration_table(y, np.array([0.1, 0.9, 0.2, 0.8])).shared_edges


def test_empty_bins_are_dropped_not_counted_as_zero_error() -> None:
    # An empty bin carries no evidence; counting it as zero error would dilute
    # ECE toward zero and flatter every model.
    y = np.array([0, 0, 1])
    p = np.array([0.01, 0.02, 0.03])
    table = calibration_table(y, p, n_bins=10, strategy="uniform")
    assert np.isfinite(table.ece)
    assert all(b.n > 0 for b in table.bins)


def test_bin_counts_and_goals_sum_to_the_input() -> None:
    y = np.array([0, 1, 0, 1, 1])
    p = np.array([0.1, 0.9, 0.2, 0.8, 0.7])
    table = calibration_table(y, p, n_bins=2)
    assert sum(b.n for b in table.bins) == 5
    assert sum(b.observed_goals for b in table.bins) == 3


def test_bin_carries_observed_and_expected_goals() -> None:
    y = np.array([1, 1, 0, 0])
    table = calibration_table(y, np.full(4, 0.5), n_bins=1)
    only = table.bins[0]
    assert only.observed_goals == 2
    assert only.expected_goals == pytest.approx(2.0)
    assert only.mean_predicted == pytest.approx(0.5)


def test_bootstrap_interval_brackets_the_point_and_is_seeded() -> None:
    rng = np.random.default_rng(1)
    p = rng.uniform(0.05, 0.95, 5_000)
    y = (rng.uniform(size=p.size) < p).astype(int)
    first = bootstrap_interval(y, p, brier, n_resamples=200, seed=7)
    second = bootstrap_interval(y, p, brier, n_resamples=200, seed=7)
    assert first.low <= first.point <= first.high
    assert (first.low, first.high) == (second.low, second.high)


def test_bootstrap_survives_a_resample_with_no_goals() -> None:
    y = np.array([0, 0, 0, 0, 1])
    p = np.array([0.01, 0.01, 0.01, 0.01, 0.9])
    interval = bootstrap_interval(y, p, log_loss_score, n_resamples=50, seed=0)
    assert np.isfinite(interval.low)


def test_bootstrap_works_on_ece() -> None:
    # ECE is the headline metric, so it needs an interval like the others.
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 5_000)
    y = (rng.uniform(size=p.size) < p).astype(int)
    interval = bootstrap_interval(
        y, p, lambda yy, pp: calibration_table(yy, pp).ece, n_resamples=50, seed=0
    )
    assert interval.low <= interval.point <= interval.high


def test_calibrator_fixes_a_known_bias() -> None:
    rng = np.random.default_rng(0)
    truth = rng.uniform(0.05, 0.6, 20_000)
    y = (rng.uniform(size=truth.size) < truth).astype(int)
    inflated = np.clip(truth * 1.8, 0, 1)
    before = calibration_table(y, inflated).ece
    calibrator = fit_calibrator(y, inflated, method="isotonic")
    after = calibration_table(y, calibrator.transform(inflated)).ece
    assert after < before / 2


def test_calibrated_output_stays_in_range() -> None:
    rng = np.random.default_rng(0)
    p = rng.uniform(0, 1, 5_000)
    y = (rng.uniform(size=5_000) < p).astype(int)
    out = fit_calibrator(y, p, method="platt").transform(np.array([0.0, 0.5, 1.0]))
    assert ((out >= 0) & (out <= 1)).all()


def test_choose_calibrator_records_its_method() -> None:
    rng = np.random.default_rng(0)
    p = rng.uniform(0.05, 0.95, 10_000)
    y = (rng.uniform(size=p.size) < p).astype(int)
    assert choose_calibrator(y, p).method in {"isotonic", "platt"}


def test_unknown_calibration_method_is_rejected() -> None:
    with pytest.raises(ValueError, match="sigmoid"):
        fit_calibrator(np.array([0, 1]), np.array([0.2, 0.8]), method="sigmoid")
