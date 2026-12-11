"""Shot population and the seasonal train/selection/calibration/test split.

Reads `openplay.shots()` directly rather than `football.shots` in Postgres:
the database holds only the frozen 2025/26 season and training needs twelve.
This is the only place in the project that sources training data from parquet.

**Three classes of row are excluded, and the counts are reported, not assumed.**
Penalties have fixed geometry and a near-constant xG, so they are trivially
learnable and would dominate the high-probability end of the calibration curve
(day 15 drew the same line). Shootout attempts are not open play. Own goals are
not shots the credited player took, and D-040 measured that all of 2025/26's
have a NULL `xg`.

Rows whose `xg` is NULL are **kept**: the training target is `is_goal`, which is
present. They only drop out of the OpenPlay *comparison*, where
`compare.comparable_subset` reports the smaller denominator explicitly.

**The split is by season and never random.** A random split would put shots
from the same match on both sides of it. Selection and calibration are separate
seasons on purpose: fitting a calibrator on the same rows that chose the model
makes the post-correction ECE optimistic, and ECE is this day's headline
number.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel

if TYPE_CHECKING:  # pragma: no cover - typing only
    import pandas as pd

COMPS: tuple[str, ...] = ("eng", "esp", "ita")

TRAIN_SEASONS: tuple[str, ...] = (
    "1415",
    "1516",
    "1617",
    "1718",
    "1819",
    "1920",
    "2021",
    "2122",
    "2223",
)
# The recency ablation answers "more data, or more similar data?". Measured
# drift inside the training window makes the question real: `is_one_on_one` is
# flagged on 0.00-0.42% of shots in seven of the nine training seasons but
# 1.76% in the test season, and `is_big_chance` climbs 12.5% -> 17.5%.
RECENCY_SEASONS: tuple[str, ...] = ("1920", "2021", "2122", "2223")
SELECTION_SEASON: str = "2324"
CALIBRATION_SEASON: str = "2425"
TEST_SEASON: str = "2526"

REQUIRED_SEASONS: tuple[str, ...] = (
    *TRAIN_SEASONS,
    SELECTION_SEASON,
    CALIBRATION_SEASON,
    TEST_SEASON,
)

# Projected immediately after load: measured 120 MB for the full shots frame
# against 23 MB for these columns, and this machine has already hit a page-file
# ceiling once while loading torch models (D-040).
KEEP_COLUMNS: tuple[str, ...] = (
    "comp",
    "season",
    "match_id",
    "event_id",
    "event_id_sub",
    "player_id",
    "is_goal",
    "is_own_goal",
    "is_penalty",
    "is_shootout",
    "is_big_chance",
    "is_header",
    "body_part",
    "play_pattern",
    "shot_zone",
    "assist_type",
    "is_set_piece",
    "is_fast_break",
    "is_volley",
    "is_first_touch",
    "is_one_on_one",
    "is_assisted",
    "is_individual_play",
    "x",
    "y",
    "distance_m",
    "visible_angle",
    "xg",
)

_EXCLUDED_FLAGS: tuple[str, ...] = ("is_penalty", "is_shootout", "is_own_goal")


class MissingSeasonError(Exception):
    """A season the split needs is absent from the frame."""


class ExclusionCounts(BaseModel):
    """How the raw frame became the modelling population."""

    raw: int
    comps_dropped: int
    penalties: int
    shootouts: int
    own_goals: int
    kept: int


@dataclass(frozen=True)
class Split:
    """The four disjoint season slices, plus the recency subset of `train`.

    A plain dataclass rather than a Pydantic model: Pydantic cannot validate a
    DataFrame without `arbitrary_types_allowed`, and a validator that validates
    nothing is worse than no validator.
    """

    train: pd.DataFrame
    selection: pd.DataFrame
    calibration: pd.DataFrame
    test: pd.DataFrame
    recency: pd.DataFrame


def load_population(*, shots: pd.DataFrame | None = None) -> tuple[pd.DataFrame, ExclusionCounts]:
    """Return the modelling population and the counts that produced it.

    `shots` is injectable so tests never touch the real parquet.
    """
    if shots is None:  # pragma: no cover - exercised by the `-m data` tests
        import openplay as op

        shots = op.shots()

    raw = len(shots)
    in_comps = shots[shots["comp"].isin(COMPS)]
    comps_dropped = raw - len(in_comps)

    counts: dict[str, int] = {}
    kept = in_comps
    for flag in _EXCLUDED_FLAGS:
        # A NULL flag is not a penalty / shootout / own goal. OpenPlay's
        # booleans are nullable; `fillna(True)` is the right reading for
        # `score_matches_events` but exactly wrong here.
        mask = kept[flag].fillna(False).astype(bool)
        counts[flag] = int(mask.sum())
        kept = kept[~mask]

    population = kept.loc[:, list(KEEP_COLUMNS)].reset_index(drop=True)
    return population, ExclusionCounts(
        raw=raw,
        comps_dropped=comps_dropped,
        penalties=counts["is_penalty"],
        shootouts=counts["is_shootout"],
        own_goals=counts["is_own_goal"],
        kept=len(population),
    )


def split_by_season(df: pd.DataFrame) -> Split:
    """Slice the population into the four season groups plus the recency subset."""
    present = set(df["season"].astype(str))
    missing = [s for s in REQUIRED_SEASONS if s not in present]
    if missing:
        raise MissingSeasonError(f"seasons absent from the population: {', '.join(missing)}")

    season = df["season"].astype(str)
    return Split(
        train=df[season.isin(TRAIN_SEASONS)].reset_index(drop=True),
        selection=df[season == SELECTION_SEASON].reset_index(drop=True),
        calibration=df[season == CALIBRATION_SEASON].reset_index(drop=True),
        test=df[season == TEST_SEASON].reset_index(drop=True),
        recency=df[season.isin(RECENCY_SEASONS)].reset_index(drop=True),
    )
