"""Putting our model next to OpenPlay's own xG, and saying where they differ.

**The reference is not privileged, and it drifts.** Measured across all twelve
seasons on the modelling population, OpenPlay's log loss sits in a 0.2594-0.2828
band and its 2025/26 value (0.2750) is mid-pack -- so the test season is *not*
in-sample for it, which was the spec's original hypothesis. What the
measurement does show is the opposite: OpenPlay over-predicts goals by 8.2% on
2025/26 (sum(xg)/goals = 1.082), the largest over-prediction of any season.
A sanely calibrated model therefore beats it on ECE cheaply, which is why the
report demands a reason for an easy win as well as for a loss.

**Two denominators, both reported.** 56 test shots have no `xg`, so the
comparable subset is smaller than the scored population. Printing one "n" for
both would be a silent lie of exactly the kind this project keeps catching in
its own benchmarks.

**Thin slices are declared, not reported.** Sixteen `shot_zone` levels over
28 016 shots leaves some levels in the tens. Everywhere else this project
refuses to report under a threshold (900 minutes; n < 20 -> `insufficient`),
and a difference analysis is not an exception.

`insample_diagnostic` is deliberately absent. The question it would answer is
settled by the measurement above; building a function, a type and a test to
regenerate a table we already have would be infrastructure for an answered
question.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np
from pydantic import BaseModel

from football_ai.ml.xg.scoring import (
    CalibrationTable,
    Interval,
    bootstrap_interval,
    brier,
    calibration_table,
    log_loss_score,
)

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence

    import pandas as pd

MIN_SLICE_N: int = 20

# `openplay_decile` is a derived dimension, not a column: spec 7 names it, and
# it is the breakdown that locates *where* the summed-goal totals diverge.
# `season` was dropped again after the first real run: the test set is one
# season, so it produced a literal one-row table.
SLICE_DIMENSIONS: tuple[str, ...] = (
    "shot_zone",
    "body_part",
    "play_pattern",
    "openplay_decile",
    "comp",
)

DECILE_COLUMN: str = "openplay_decile"
N_LARGEST_DISAGREEMENTS: int = 15


class ModelScore(BaseModel):
    """One model on one test set, with an interval for every headline metric."""

    name: str
    n: int
    calibrated: bool
    calibrator_method: str | None
    log_loss: float
    brier: float
    ece: float
    log_loss_ci: Interval
    brier_ci: Interval
    ece_ci: Interval
    calibration: CalibrationTable
    predicted_goals: float
    actual_goals: int


class ComparableSlice(BaseModel):
    """How many rows both models could be scored on, and what dropped out."""

    n_scored: int
    n_dropped_null_xg: int


class Disagreement(BaseModel):
    """One shot where we and OpenPlay disagree most, with its attributes."""

    match_id: int
    event_id: int
    ours: float
    openplay: float
    is_goal: bool
    shot_zone: str
    body_part: str
    play_pattern: str
    distance_m: float


class SliceDiff(BaseModel):
    """One level of one dimension: us, OpenPlay, and what actually happened."""

    dimension: str
    level: str
    n: int
    n_openplay: int
    mean_ours: float
    mean_openplay: float
    observed_rate: float
    scope: Literal["reported", "insufficient"]


def score_model(
    name: str,
    y: np.ndarray,
    p: np.ndarray,
    *,
    edges: np.ndarray | None,
    calibrated: bool,
    calibrator_method: str | None,
    n_resamples: int = 1000,
) -> ModelScore:
    """Score one model, carrying its own n and its own calibration provenance."""
    truth = np.asarray(y, dtype=int)
    prob = np.asarray(p, dtype=float)
    table = calibration_table(truth, prob, edges=edges)

    return ModelScore(
        name=name,
        n=int(truth.size),
        calibrated=calibrated,
        calibrator_method=calibrator_method,
        log_loss=log_loss_score(truth, prob),
        brier=brier(truth, prob),
        ece=table.ece,
        log_loss_ci=bootstrap_interval(truth, prob, log_loss_score, n_resamples=n_resamples),
        brier_ci=bootstrap_interval(truth, prob, brier, n_resamples=n_resamples),
        ece_ci=bootstrap_interval(
            truth,
            prob,
            lambda yy, pp: calibration_table(yy, pp, edges=edges).ece,
            n_resamples=n_resamples,
        ),
        calibration=table,
        predicted_goals=float(prob.sum()),
        actual_goals=int(truth.sum()),
    )


def comparable_subset(
    df: pd.DataFrame, p: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, ComparableSlice]:
    """Restrict to rows where OpenPlay has an xg, so both are scored on the same shots."""
    prob = np.asarray(p, dtype=float)
    keep = df["xg"].notna().to_numpy()
    truth = df.loc[keep, "is_goal"].fillna(False).astype(bool).astype(int).to_numpy()
    theirs = df.loc[keep, "xg"].to_numpy(dtype=float)
    return (
        truth,
        prob[keep],
        theirs,
        ComparableSlice(n_scored=int(keep.sum()), n_dropped_null_xg=int((~keep).sum())),
    )


def _with_decile(frame: pd.DataFrame) -> pd.DataFrame:
    """Label each row by the decile of OpenPlay's xg, NaN rows in their own bucket."""
    values = frame["xg"].to_numpy(dtype=float)
    labels = np.full(len(frame), "xg yok", dtype=object)
    present = ~np.isnan(values)
    if present.any():
        edges = np.unique(np.quantile(values[present], np.linspace(0, 1, 11)))
        index = np.clip(np.digitize(values[present], edges[1:-1], right=False), 0, len(edges) - 2)
        labels[present] = [f"D{slot + 1} {edges[slot]:.3f}-{edges[slot + 1]:.3f}" for slot in index]
    return frame.assign(**{DECILE_COLUMN: labels})


def slice_differences(
    df: pd.DataFrame,
    p_ours: np.ndarray,
    dimensions: Sequence[str] = SLICE_DIMENSIONS,
) -> list[SliceDiff]:
    """Where do we and OpenPlay disagree, and is the slice thick enough to say?"""
    prob = np.asarray(p_ours, dtype=float)
    frame = df.assign(ours_pred=prob)
    frame = frame.assign(goal_flag=frame["is_goal"].fillna(False).astype(bool).astype(int))
    if DECILE_COLUMN in dimensions:
        frame = _with_decile(frame)

    diffs: list[SliceDiff] = []
    for dimension in dimensions:
        levels = frame[dimension].astype("object").where(frame[dimension].notna(), "none")
        for level, group in frame.groupby(levels, dropna=False, observed=True):
            theirs = group["xg"].to_numpy(dtype=float)
            present = ~np.isnan(theirs)
            count = len(group)
            diffs.append(
                SliceDiff(
                    dimension=dimension,
                    level=str(level),
                    n=count,
                    # Separate from `n`: mean_openplay can only average the rows
                    # where OpenPlay has a value, and one printed row must not
                    # carry two silent denominators.
                    n_openplay=int(present.sum()),
                    mean_ours=float(group["ours_pred"].mean()),
                    mean_openplay=float(theirs[present].mean()) if present.any() else 0.0,
                    observed_rate=float(group["goal_flag"].mean()),
                    scope="reported" if count >= MIN_SLICE_N else "insufficient",
                )
            )
    return diffs


def largest_disagreements(
    df: pd.DataFrame, p_ours: np.ndarray, *, n: int = N_LARGEST_DISAGREEMENTS
) -> list[Disagreement]:
    """The shots where we and OpenPlay differ most, largest gap first."""
    prob = np.asarray(p_ours, dtype=float)
    frame = df.assign(ours_pred=prob)
    frame = frame[frame["xg"].notna()]
    gap = (frame["ours_pred"] - frame["xg"].astype(float)).abs()
    worst = frame.assign(gap=gap).nlargest(n, "gap")
    return [
        Disagreement(
            match_id=int(row.match_id),
            event_id=int(row.event_id),
            ours=float(row.ours_pred),
            openplay=float(row.xg),
            is_goal=bool(row.is_goal),
            shot_zone=str(row.shot_zone),
            body_part=str(row.body_part),
            play_pattern=str(row.play_pattern) if row.play_pattern is not None else "none",
            distance_m=float(row.distance_m),
        )
        for row in worst.itertuples(index=False)
    ]
