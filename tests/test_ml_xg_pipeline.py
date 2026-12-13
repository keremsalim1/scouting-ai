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


def test_each_model_is_scored_both_raw_and_calibrated(run) -> None:
    """Spec 6.6: before AND after numbers are both reported.

    The first implementation calibrated every non-baseline fit unconditionally
    and scored only the corrected vector, which made two claims unverifiable.
    The worse one: the `class_weight='balanced'` diagnostic exists to measure
    what rebalancing costs calibration, but isotonic regression absorbs most of
    a monotone probability distortion -- which is exactly what class weighting
    produces. So the published 0.0060 -> 0.0066 ECE delta measured the residual
    after correction, not the harm.
    """
    names = {score.name for score in run.scores}
    calibrated = {n for n in names if n.endswith("_calibrated")}
    assert calibrated
    for name in calibrated:
        assert name.removesuffix("_calibrated") in names


def test_raw_and_calibrated_scores_declare_which_they_are(run) -> None:
    for score in run.scores:
        assert score.calibrated is score.name.endswith("_calibrated")
        if score.calibrated:
            assert score.calibrator_method in {"isotonic", "platt"}
        else:
            assert score.calibrator_method is None


def test_slice_openplay_mean_uses_the_same_rows_as_its_n(run) -> None:
    # n over all rows while mean_openplay was a nanmean over the xg-present
    # subset put two denominators in one printed row.
    for diff in run.slice_diffs:
        assert diff.n == diff.n_openplay or diff.n_openplay < diff.n


def test_xg_decile_is_a_slice_dimension(run) -> None:
    # Spec 7 names this breakdown: it is the one that locates where the
    # summed-goals totals diverge.
    assert any(d.dimension == "openplay_decile" for d in run.slice_diffs)


def test_largest_disagreements_are_listed(run) -> None:
    assert run.largest_disagreements
    first = run.largest_disagreements[0]
    assert abs(first.ours - first.openplay) >= abs(
        run.largest_disagreements[-1].ours - run.largest_disagreements[-1].openplay
    )


def test_shipped_model_is_chosen_by_the_selection_season(run) -> None:
    """Which model gets persisted is a measurement, not a constant.

    It was a constant: `PRIMARY_MODEL = "lightgbm"`, written before any numbers
    existed and never revisited. The selection reads the 2324 selection season
    only -- choosing by test-season metrics would be model selection on the test
    set, which is the one rule this day guards hardest.
    """
    assert run.shipped_model
    assert run.selection_ranking
    best = min(run.selection_ranking, key=lambda row: row.selection_log_loss)
    assert run.shipped_model.startswith(best.name)


def test_selection_excludes_the_baseline_and_the_diagnostic(run) -> None:
    names = {row.name for row in run.selection_ranking}
    assert "baseline_rate" not in names
    assert not any("diagnostic" in name for name in names)


def test_selection_ranking_never_carries_a_test_season_number(run) -> None:
    # Guard against the fix quietly becoming "pick the best test score".
    test_log_losses = {round(s.log_loss, 6) for s in run.scores}
    for row in run.selection_ranking:
        assert round(row.selection_log_loss, 6) not in test_log_losses


def test_report_names_the_shipped_model_and_why(run) -> None:
    md = render_markdown(run)
    assert run.shipped_model in md
    assert "Gönderilen model" in md


def test_persisted_vector_is_the_shipped_model_not_another_one(run) -> None:
    """The stored rows must hold the vector their label names.

    They did not. `model_name` was set from the selection while the values were
    still taken from `raw[PRIMARY_MODEL]`, so two runs wrote the raw `lightgbm`
    vector under the label `lightgbm_big_chance_calibrated`. Nothing caught it:
    the row count matched, the orphan count was zero, and the comment above the
    write asserted the values were calibrated. Row counts and foreign-key health
    say nothing about which numbers are in the column.
    """
    assert run.shipped_digest
    assert run.shipped_digest == run.digests[run.shipped_model]
