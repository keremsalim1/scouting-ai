"""Day 18 — the whole pipeline, wired together.

`grid=TEST_GRID` and a small `n_resamples` keep this file from fitting the real
grid twice per test. The real run uses `GRID` and 1000 resamples.
"""

from __future__ import annotations

import pandas as pd
import pytest

from football_ai.ml.xg.models import TEST_GRID
from football_ai.ml.xg.pipeline import run_pipeline
from football_ai.ml.xg.report import render_markdown


@pytest.fixture(scope="module")
def run(synthetic_shots_module: pd.DataFrame):
    return run_pipeline(shots=synthetic_shots_module, write=False, n_resamples=20, grid=TEST_GRID)


def test_pipeline_runs_without_a_database(run) -> None:
    # Training and evaluation must not need a container: coupling them would
    # make the day's acceptance run impossible to reproduce without Docker.
    assert run.write.status == "skipped"


def test_pipeline_scores_every_planned_model(run) -> None:
    names = {score.name for score in run.scores}
    assert names >= {
        "baseline_rate",
        "logistic",
        "lightgbm",
        "lightgbm_recency",
        "openplay",
    }


def test_pipeline_includes_the_balanced_diagnostic(run) -> None:
    # The learning objective is kept by measuring the harm, not by applying it.
    assert any("balanced" in score.name for score in run.scores)


def test_pipeline_includes_both_feature_variants(run) -> None:
    names = {score.name for score in run.scores}
    assert any("big_chance" in name for name in names)


def test_every_model_is_scored_on_shared_bin_edges(run) -> None:
    # Per-model quantile edges would measure each model with its own ruler.
    #
    # The invariant is *not* that every model has the same bins: empty bins are
    # dropped, so a constant-prediction model like `baseline_rate` legitimately
    # occupies one bin while a spread-out model occupies ten. What must hold is
    # that wherever two models share a bin's lower edge, they agree on its upper
    # edge -- that is what "one ruler" means.
    assert all(score.calibration.shared_edges for score in run.scores)
    uppers: dict[float, set[float]] = {}
    for score in run.scores:
        for b in score.calibration.bins:
            uppers.setdefault(b.lower, set()).add(b.upper)
    assert all(len(found) == 1 for found in uppers.values())


def test_a_constant_model_still_collapses_to_one_bin(run) -> None:
    # The flip side of the shared-edge invariant, and the reason
    # n_bins_effective is a reported field rather than an assumed one.
    baseline = next(s for s in run.scores if s.name == "baseline_rate")
    assert baseline.calibration.n_bins_effective == 1
    assert baseline.calibration.n_bins_requested > 1


def test_every_model_is_scored_on_the_same_rows(run) -> None:
    sizes = {score.n for score in run.scores}
    assert len(sizes) == 1
    assert sizes.pop() == run.comparable.n_scored


def test_pipeline_reports_the_reference_for_every_season(run) -> None:
    assert len(run.openplay_by_season) == 12


def test_pipeline_reports_feature_drift(run) -> None:
    features = {row.feature for row in run.drift_table}
    assert "is_one_on_one" in features
    assert "is_big_chance" in features


def test_pipeline_renders_a_report(run) -> None:
    assert "## Sonuçlar" in render_markdown(run)


def test_pipeline_records_a_digest_per_model(run) -> None:
    assert set(run.digests) >= {"logistic", "lightgbm"}


def test_pipeline_is_deterministic(synthetic_shots_module: pd.DataFrame) -> None:
    first = run_pipeline(shots=synthetic_shots_module, write=False, n_resamples=5, grid=TEST_GRID)
    second = run_pipeline(shots=synthetic_shots_module, write=False, n_resamples=5, grid=TEST_GRID)
    assert first.digests == second.digests


def test_a_run_survives_a_round_trip_through_json(run, tmp_path) -> None:
    """Running and rendering are separable, so a report fix costs nothing.

    The real run takes ~9 minutes (measured 538 s). Day 16 split running from
    grading and day
    17 cached the judge's verdicts for exactly this reason: a wording fix in the
    report must not cost another full run. Without this, finding one missing
    sentence means paying another 9 minutes or shipping a report you know is
    incomplete.
    """
    from football_ai.ml.xg.pipeline import load_run, save_run

    path = save_run(run, tmp_path / "run.json")
    restored = load_run(path)
    assert restored.digests == run.digests
    assert [s.name for s in restored.scores] == [s.name for s in run.scores]
    assert restored.scores[0].ece == pytest.approx(run.scores[0].ece)
    assert restored.duration_seconds == pytest.approx(run.duration_seconds)
