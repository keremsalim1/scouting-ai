"""The whole run: load, split, fit, calibrate, score, compare, render.

**One ruler for every model.** Bin edges are derived once, from the *pooled*
test-season predictions of every model, and then handed to each `score_model`
call. Letting each model derive its own quantile edges would measure a sharp
model and a blunt one against different bins, so their ECE numbers would not be
comparable -- which is the one thing a comparison must not do. Pooled quantiles
rather than a uniform [0, 1] grid because almost every prediction is under 0.4;
a uniform grid would leave most bins empty and concentrate the whole dataset in
two of them.

**The test season is touched once.** The grid and early stopping read 2324, the
calibrator reads 2425, and only then is 2526 scored.

**No database.** Training and evaluation need parquet alone; `write=True` is the
only path that opens a connection, and it reports its outcome rather than
raising (see `persist`).
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import numpy as np

from football_ai.ml.xg import data as xgdata
from football_ai.ml.xg.compare import (
    comparable_subset,
    largest_disagreements,
    score_model,
    slice_differences,
)
from football_ai.ml.xg.models import (
    DETERMINISM_PARAMS,
    GRID,
    coefficient_table,
    feature_importance,
    fit_baseline_rate,
    fit_lightgbm,
    fit_logistic,
    predict,
    prediction_digest,
)
from football_ai.ml.xg.persist import PredictionRow, model_version, persist
from football_ai.ml.xg.report import DriftRow, SeasonReference, SelectionRow, XgModelRun
from football_ai.ml.xg.scoring import bin_edges, brier, choose_calibrator, log_loss_score

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence
    from pathlib import Path

    import pandas as pd

    from football_ai.ml.xg.models import FitResult

DRIFT_FEATURES: tuple[str, ...] = ("is_one_on_one", "is_big_chance")
# Which fit's predictions get stored is decided by measurement, not by this
# module. `PRIMARY_MODEL` used to be a bare constant chosen before any numbers
# existed; it now only names the fit whose feature importances the report
# prints. `select_shipped` picks what is persisted, reading the selection
# season alone.
PRIMARY_MODEL: str = "lightgbm"
CALIBRATED_SUFFIX: str = "_calibrated"
EXCLUDED_FROM_SELECTION: tuple[str, ...] = ("baseline_rate",)
N_BINS: int = 10


def _reference_by_season(population: pd.DataFrame) -> list[SeasonReference]:
    """OpenPlay's own xG, scored per season on rows where it has a value.

    This is the table that replaced a planned `insample_diagnostic` function:
    the question "did OpenPlay see the test season?" is answered by reading it,
    so building code to regenerate it would be infrastructure for a settled
    question.
    """
    scored = population[population["xg"].notna()]
    rows: list[SeasonReference] = []
    for season, group in scored.groupby(scored["season"].astype(str)):
        truth = group["is_goal"].fillna(False).astype(bool).astype(int).to_numpy()
        theirs = group["xg"].to_numpy(dtype=float)
        goals = int(truth.sum())
        rows.append(
            SeasonReference(
                season=str(season),
                n=len(group),
                log_loss=log_loss_score(truth, theirs),
                brier=brier(truth, theirs),
                xg_over_goals=float(theirs.sum() / goals) if goals else 0.0,
            )
        )
    return rows


def _drift_table(population: pd.DataFrame) -> list[DriftRow]:
    """How often each drifting feature is flagged, per season."""
    rows: list[DriftRow] = []
    for season, group in population.groupby(population["season"].astype(str)):
        for feature in DRIFT_FEATURES:
            share = float(group[feature].fillna(False).astype(bool).mean())
            rows.append(DriftRow(season=str(season), feature=feature, share=share))
    return rows


def _fits(split: xgdata.Split, grid: Sequence[dict[str, Any]]) -> list[FitResult]:
    """Every production fit, plus the one diagnostic."""
    return [
        fit_baseline_rate(split),
        fit_logistic(split, with_big_chance=False),
        fit_logistic(split, with_big_chance=True),
        fit_lightgbm(split, with_big_chance=False, grid=grid),
        fit_lightgbm(split, with_big_chance=True, grid=grid),
        fit_lightgbm(split, with_big_chance=False, seasons=xgdata.RECENCY_SEASONS, grid=grid),
        fit_lightgbm(split, with_big_chance=False, class_weight="balanced", grid=grid),
    ]


def _selection_ranking(fits: Sequence[FitResult], split: xgdata.Split) -> list[SelectionRow]:
    """Score every candidate on the selection season. Never touches test.

    Choosing by test-season metrics would be model selection on the test set,
    which is the rule this day guards hardest. The diagnostic fit and the
    trivial baseline are not candidates: one exists to measure harm, the other
    cannot tell one shot from another.
    """
    truth = split.selection["is_goal"].fillna(False).astype(bool).astype(int).to_numpy()
    rows: list[SelectionRow] = []
    for fit in fits:
        if fit.is_diagnostic or fit.name in EXCLUDED_FROM_SELECTION:
            continue
        rows.append(
            SelectionRow(
                name=_label(fit),
                selection_log_loss=log_loss_score(truth, predict(fit, split.selection)),
            )
        )
    return rows


def select_shipped(ranking: Sequence[SelectionRow], available: Sequence[str]) -> str:
    """The label whose predictions are persisted.

    Calibrated over raw is a *declared* policy rather than an empirical choice:
    the calibrator is fitted on 2425, so comparing raw against calibrated on
    that same season would be choosing on the data the calibrator saw. The
    day's criterion is calibration and the correction comes from a held-out
    season, so the corrected vector ships.
    """
    best = min(ranking, key=lambda row: row.selection_log_loss)
    calibrated = f"{best.name}{CALIBRATED_SUFFIX}"
    return calibrated if calibrated in available else best.name


def _label(fit: FitResult) -> str:
    """Report name: the fit's name, plus the variant when it disambiguates."""
    if fit.variant == "with_big_chance":
        return f"{fit.name}_big_chance"
    return fit.name


def run_pipeline(
    *,
    shots: pd.DataFrame | None = None,
    write: bool = False,
    n_resamples: int = 1000,
    grid: Sequence[dict[str, Any]] = GRID,
) -> XgModelRun:
    """Train, measure, compare, and optionally persist. Returns everything."""
    started = time.perf_counter()

    population, exclusions = xgdata.load_population(shots=shots)
    split = xgdata.split_by_season(population)

    fits = _fits(split, grid)

    # Calibrator per fit, fitted only on the calibration season.
    calibrators: dict[str, Any] = {}
    for fit in fits:
        if fit.name == "baseline_rate":
            continue
        truth = split.calibration["is_goal"].fillna(False).astype(bool).astype(int).to_numpy()
        calibrators[_label(fit)] = choose_calibrator(truth, predict(fit, split.calibration))

    # Two vectors per fit: raw, and calibrated. Scoring only the calibrated one
    # made two of the spec's claims unverifiable. The worse case was the
    # class_weight diagnostic: isotonic regression absorbs most of a monotone
    # probability distortion, which is exactly what rebalancing produces, so a
    # post-correction ECE measures the residual rather than the harm.
    raw: dict[str, np.ndarray] = {}
    for fit in fits:
        label = _label(fit)
        values = predict(fit, split.test)
        raw[label] = values
        calibrator = calibrators.get(label)
        if calibrator is not None:
            raw[f"{label}{CALIBRATED_SUFFIX}"] = calibrator.transform(values)

    # One ruler: pooled quantile edges over every model's test predictions,
    # plus OpenPlay's own xg so the reference is binned on the same scale.
    reference_all = split.test["xg"].to_numpy(dtype=float)
    pooled = np.concatenate([*raw.values(), reference_all[~np.isnan(reference_all)]])
    edges = bin_edges(pooled, n_bins=N_BINS, strategy="quantile")

    scores = []
    info = None
    for label, values in raw.items():
        truth, ours, _theirs, info = comparable_subset(split.test, values)
        base = label.removesuffix(CALIBRATED_SUFFIX)
        is_calibrated = label.endswith(CALIBRATED_SUFFIX)
        scores.append(
            score_model(
                label,
                truth,
                ours,
                edges=edges,
                calibrated=is_calibrated,
                calibrator_method=(calibrators[base].method if is_calibrated else None),
                n_resamples=n_resamples,
            )
        )

    truth, _ours, theirs, info = comparable_subset(split.test, raw[PRIMARY_MODEL])
    scores.append(
        score_model(
            "openplay",
            truth,
            theirs,
            edges=edges,
            calibrated=False,
            calibrator_method=None,
            n_resamples=n_resamples,
        )
    )

    primary = next(fit for fit in fits if _label(fit) == PRIMARY_MODEL)
    linear = next(fit for fit in fits if _label(fit) == "logistic")

    ranking = _selection_ranking(fits, split)
    _SHIPPED = select_shipped(ranking, list(raw))
    version = model_version()
    rows = [
        PredictionRow(
            match_id=int(row.match_id),
            event_id=int(row.event_id),
            event_id_sub=int(row.event_id_sub),
            comp=str(row.comp),
            season=str(row.season),
            xg_pred=float(value),
        )
        for row, value in zip(split.test.itertuples(index=False), raw[_SHIPPED], strict=True)
    ]
    # Both the label and the values come from `_SHIPPED`. They did not: the name
    # was taken from the selection while the values still came from
    # `PRIMARY_MODEL`, so two runs stored the raw `lightgbm` vector under the
    # label `lightgbm_big_chance_calibrated`. The row count matched and the
    # orphan count was zero throughout, because neither looks at the numbers in
    # the column -- `shipped_digest` is what makes the identity checkable.
    write_result = persist(model_name=_SHIPPED, model_version=version, rows=rows, enabled=write)

    return XgModelRun(
        scores=scores,
        exclusions=exclusions,
        split_sizes={
            "train": len(split.train),
            "selection": len(split.selection),
            "calibration": len(split.calibration),
            "test": len(split.test),
        },
        comparable=info,
        slice_diffs=slice_differences(split.test, raw[_SHIPPED]),
        largest_disagreements=largest_disagreements(split.test, raw[_SHIPPED]),
        openplay_by_season=_reference_by_season(population),
        drift_table=_drift_table(population),
        shipped_model=_SHIPPED,
        shipped_digest=prediction_digest(raw[_SHIPPED]),
        selection_ranking=ranking,
        grid=[dict(candidate) for candidate in grid],
        determinism_params=dict(DETERMINISM_PARAMS),
        digests={label: prediction_digest(values) for label, values in raw.items()},
        write=write_result,
        coefficients=coefficient_table(linear),
        importances=feature_importance(primary),
        duration_seconds=time.perf_counter() - started,
    )


def save_run(run: XgModelRun, path: Path) -> Path:
    """Store a finished run so the report can be re-rendered for free.

    The real run takes about 9 minutes (measured 538 s), almost all of it in the
    16 LightGBM fits the grid implies.
    Day 16 separated running from grading and day 17 cached the judge's
    verdicts for the same reason: once the expensive part is done, fixing a
    sentence in the report must not cost another full run. Without this, a
    missing caveat is a choice between another 9 minutes and shipping a report you
    know is incomplete.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    return path


def load_run(path: Path) -> XgModelRun:
    """Rebuild a stored run. Renders at $0 and in milliseconds."""
    return XgModelRun.model_validate_json(path.read_text(encoding="utf-8"))
