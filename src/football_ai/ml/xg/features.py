"""The pre-shot feature matrix, and the guard that keeps it pre-shot.

`FORBIDDEN_COLUMNS` is enforced by a test, not by this docstring. Two reasons a
column lands there:

* **Timing.** `result`, `is_on_target`, `is_blocked`, `shot_target`,
  `goal_mouth_y/z`, `blocked_x/y` and `is_disallowed` are only known after the
  shot has been taken. Feeding them would improve log loss dramatically and
  make the number meaningless -- it would be a post-shot model (PSxG), which is
  a legitimate thing to build but is not comparable to OpenPlay's xG.
* **Circularity.** `xg` and `xg_model` are the reference we are measured
  against. A model that reads them is not an independent estimate.

**One-hot levels are declared, not inferred from whatever slice is in hand.**
Inferring them would give the train and test matrices different columns
whenever a level happened to be absent from one of them. The declared lists
were measured against the full modelling population (338 503 rows): 4 body
parts, 6 play patterns, 16 shot zones, 6 assist types.

**A NULL category is a level, not missing data.** Measured: of 84 478 rows with
no `assist_type`, 84 454 have `is_assisted = False` -- NULL means "nobody
assisted it". `play_pattern` has exactly one NULL row in the whole population
and gets the same treatment, because a special case for one row is more
fragile than a consistent rule.

**`is_header` is dropped.** Measured: it equals `body_part == "Head"` on all
338 503 rows, so it is a duplicate of a one-hot column.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Mapping

FORBIDDEN_COLUMNS: frozenset[str] = frozenset(
    {
        "result",
        "is_goal",
        "is_on_target",
        "is_blocked",
        "is_disallowed",
        "shot_target",
        "goal_mouth_y",
        "goal_mouth_z",
        "blocked_x",
        "blocked_y",
        "xg",
        "xg_model",
    }
)

TARGET: str = "is_goal"
BIG_CHANCE: str = "is_big_chance"
ASSIST_TYPE_NONE: str = "none"
LATERAL_DEV: str = "lateral_dev"

RAW_NUMERIC: tuple[str, ...] = ("distance_m", "visible_angle", "x", "y")
NUMERIC_FEATURES: tuple[str, ...] = (*RAW_NUMERIC, LATERAL_DEV)

CATEGORICAL_LEVELS: Mapping[str, tuple[str, ...]] = {
    "body_part": ("Head", "Left Foot", "Other Body Part", "Right Foot"),
    "play_pattern": (
        "Direct Freekick",
        "Fast Break",
        "From Corner",
        "Regular Play",
        "Set Piece",
        "Throwin Set Piece",
        ASSIST_TYPE_NONE,
    ),
    "shot_zone": (
        "Box Centre",
        "Box Left",
        "Box Right",
        "Deep Box Left",
        "Deep Box Right",
        "Out Of Box Centre",
        "Out Of Box Deep Left",
        "Out Of Box Deep Right",
        "Out Of Box Left",
        "Out Of Box Right",
        "Small Box Centre",
        "Small Box Left",
        "Small Box Right",
        "Thirty Five Plus Centre",
        "Thirty Five Plus Left",
        "Thirty Five Plus Right",
    ),
    "assist_type": (
        "corner",
        "cross",
        "free_kick",
        "other",
        "pass",
        "through_ball",
        ASSIST_TYPE_NONE,
    ),
}

BOOLEAN_FEATURES: tuple[str, ...] = (
    "is_set_piece",
    "is_fast_break",
    "is_volley",
    "is_first_touch",
    "is_one_on_one",
    "is_assisted",
    "is_individual_play",
)


class UnknownLevelError(Exception):
    """A categorical value outside the declared levels."""


def _one_hot_names() -> list[str]:
    return [
        f"{column}_{level}" for column, levels in CATEGORICAL_LEVELS.items() for level in levels
    ]


def feature_columns(*, with_big_chance: bool) -> list[str]:
    """Every column of the design matrix, in the order `build_matrix` emits."""
    columns = [*NUMERIC_FEATURES, *_one_hot_names(), *BOOLEAN_FEATURES]
    if with_big_chance:
        columns.append(BIG_CHANCE)
    return columns


def build_matrix(df: pd.DataFrame, *, with_big_chance: bool) -> tuple[pd.DataFrame, pd.Series]:
    """Return the design matrix and the `is_goal` target, aligned row for row."""
    frame = pd.DataFrame(index=df.index)

    for column in RAW_NUMERIC:
        frame[column] = df[column].astype("float64")
    frame[LATERAL_DEV] = (df["y"].astype("float64") - 50.0).abs()

    for column, levels in CATEGORICAL_LEVELS.items():
        # `astype("object")` first: the real parquet stores these as pandas
        # Categorical, and `fillna` with a value outside the existing
        # categories raises `TypeError: Cannot setitem on a Categorical with a
        # new category`. The synthetic fixtures are plain object dtype, so only
        # the `-m data` tests see this.
        raw = df[column].astype("object")
        values = raw.where(raw.notna(), ASSIST_TYPE_NONE).astype(str)
        unknown = sorted(set(values) - set(levels))
        if unknown:
            raise UnknownLevelError(f"{column} has undeclared level(s): {', '.join(unknown)}")
        for level in levels:
            frame[f"{column}_{level}"] = (values == level).astype("float64")

    for column in BOOLEAN_FEATURES:
        frame[column] = df[column].fillna(False).astype(bool).astype("float64")

    if with_big_chance:
        frame[BIG_CHANCE] = df[BIG_CHANCE].fillna(False).astype(bool).astype("float64")

    target = df[TARGET].fillna(False).astype(bool).astype("int64")
    return frame.loc[:, feature_columns(with_big_chance=with_big_chance)], target
