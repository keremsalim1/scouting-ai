"""Day 18 — the pre-shot feature matrix and its leakage guard.

The guard is structural, not a comment: a test asserts the intersection of the
feature set and the forbidden set is empty. Feeding post-shot columns
(`is_on_target`, `goal_mouth_z`, `result`) would improve log loss dramatically
and make the result meaningless, and `xg` itself is forbidden for a second
reason -- it is the reference we are measuring against, so a model that reads
it is not an independent estimate.
"""

from __future__ import annotations

import pandas as pd
import pytest

from football_ai.ml.xg.data import load_population
from football_ai.ml.xg.features import (
    ASSIST_TYPE_NONE,
    BIG_CHANCE,
    FORBIDDEN_COLUMNS,
    UnknownLevelError,
    build_matrix,
    feature_columns,
)


def test_no_feature_is_forbidden() -> None:
    for variant in (True, False):
        assert not set(feature_columns(with_big_chance=variant)) & FORBIDDEN_COLUMNS


def test_forbidden_set_covers_every_post_shot_column() -> None:
    assert {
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
    } == FORBIDDEN_COLUMNS


def test_big_chance_only_in_the_with_variant() -> None:
    assert BIG_CHANCE in feature_columns(with_big_chance=True)
    assert BIG_CHANCE not in feature_columns(with_big_chance=False)


def test_is_header_is_dropped_as_redundant() -> None:
    # Measured: is_header == (body_part == "Head") on all 338,503 rows, so it
    # carries nothing the one-hot encoding does not already have.
    assert "is_header" not in feature_columns(with_big_chance=True)


def test_null_assist_type_becomes_an_explicit_level(synthetic_shots: pd.DataFrame) -> None:
    # Measured: 84,454 of 84,478 NULLs have is_assisted = False, so NULL means
    # "nobody assisted it" -- a level, not missing data.
    matrix, _ = build_matrix(synthetic_shots, with_big_chance=False)
    assert matrix[f"assist_type_{ASSIST_TYPE_NONE}"].sum() > 0


def test_matrix_columns_do_not_depend_on_the_slice(synthetic_shots: pd.DataFrame) -> None:
    whole, _ = build_matrix(synthetic_shots, with_big_chance=False)
    sliver, _ = build_matrix(synthetic_shots.head(5), with_big_chance=False)
    assert list(whole.columns) == list(sliver.columns)


def test_unknown_category_level_raises(synthetic_shots: pd.DataFrame) -> None:
    # A fixed level list keeps train and test columns aligned, but it must not
    # silently drop a level a future OpenPlay release introduces.
    rogue = synthetic_shots.copy()
    rogue.loc[rogue.index[0], "shot_zone"] = "Teleported In"
    with pytest.raises(UnknownLevelError, match="Teleported In"):
        build_matrix(rogue, with_big_chance=False)


def test_matrix_has_no_nulls_and_target_is_binary(synthetic_shots: pd.DataFrame) -> None:
    matrix, target = build_matrix(synthetic_shots, with_big_chance=False)
    assert not matrix.isna().any().any()
    assert set(target.unique()) <= {0, 1}


def test_centre_line_deviation_is_derived(synthetic_shots: pd.DataFrame) -> None:
    # Day 8's reasoning: raw y puts mirror-image positions at opposite extremes.
    matrix, _ = build_matrix(synthetic_shots, with_big_chance=False)
    assert (matrix["lateral_dev"] >= 0).all()


def test_variant_adds_exactly_one_column(synthetic_shots: pd.DataFrame) -> None:
    without, _ = build_matrix(synthetic_shots, with_big_chance=False)
    with_bc, _ = build_matrix(synthetic_shots, with_big_chance=True)
    assert len(with_bc.columns) == len(without.columns) + 1


def test_matrix_rows_line_up_with_the_input(synthetic_shots: pd.DataFrame) -> None:
    matrix, target = build_matrix(synthetic_shots, with_big_chance=False)
    assert len(matrix) == len(target) == len(synthetic_shots)


@pytest.mark.data
def test_measured_data_facts_still_hold() -> None:
    df, _ = load_population()
    assert (df["is_header"].fillna(False) == (df["body_part"] == "Head")).all()
    null_assist = df[df["assist_type"].isna()]
    assert len(null_assist) == 84_478
    assert int((~null_assist["is_assisted"].fillna(False)).sum()) == 84_454
    # The 24 contradictory rows (assisted, but no assist type) are a known,
    # reported quantity rather than a silent imputation.
    assert int(null_assist["is_assisted"].fillna(False).sum()) == 24


@pytest.mark.data
def test_every_real_category_level_is_declared() -> None:
    # The guard in test_unknown_category_level_raises is only safe if the
    # declared levels actually cover the real data.
    df, _ = load_population()
    matrix, _ = build_matrix(df, with_big_chance=True)
    assert len(matrix) == len(df)
