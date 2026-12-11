"""Day 18 — shot population and seasonal split.

These tests run on a synthetic frame, never on the real parquet. CI has no
dataset and raw parquet never enters git, so a unit test that needed real rows
could not run there. Synthetic rows also let us build the adversarial cases the
real data happens not to contain (a missing season, a shootout shot).

The two `-m data` tests at the bottom are the ones that pin the measured
figures the plan and spec quote.
"""

from __future__ import annotations

import itertools

import pandas as pd
import pytest

from football_ai.ml.xg.data import (
    KEEP_COLUMNS,
    MissingSeasonError,
    load_population,
    split_by_season,
)

ALL_SEASONS = (
    "1415",
    "1516",
    "1617",
    "1718",
    "1819",
    "1920",
    "2021",
    "2122",
    "2223",
    "2324",
    "2425",
    "2526",
)


def _row(match_id: int, event_id: int, season: str, comp: str = "eng", **over: object) -> dict:
    base = {
        "comp": comp,
        "season": season,
        "match_id": match_id,
        "event_id": event_id,
        "event_id_sub": 0,
        "player_id": 100 + (event_id % 7),
        "is_goal": event_id % 9 == 0,
        "is_own_goal": False,
        "is_penalty": False,
        "is_shootout": False,
        "is_big_chance": event_id % 5 == 0,
        "body_part": ("Right Foot", "Left Foot", "Head", "Other Body Part")[event_id % 4],
        "play_pattern": ("Regular Play", "From Corner", "Set Piece")[event_id % 3],
        "shot_zone": ("Box Centre", "Out Of Box Centre", "Small Box Left")[event_id % 3],
        "assist_type": ("pass", "cross", None)[event_id % 3],
        "is_assisted": event_id % 3 != 2,
        "is_set_piece": event_id % 6 == 0,
        "is_fast_break": False,
        "is_volley": event_id % 11 == 0,
        "is_first_touch": event_id % 4 == 0,
        "is_one_on_one": event_id % 13 == 0,
        "is_individual_play": event_id % 2 == 0,
        "is_header": ("Right Foot", "Left Foot", "Head", "Other Body Part")[event_id % 4] == "Head",
        "x": 80.0 + (event_id % 15),
        "y": 30.0 + (event_id % 40),
        "distance_m": 10.0 + (event_id % 20),
        "visible_angle": 0.2 + (event_id % 10) / 50,
        "xg": 0.05 + (event_id % 17) / 40,
    }
    base.update(over)
    return base


@pytest.fixture
def synthetic_shots() -> pd.DataFrame:
    """One frame covering all 12 seasons, with every excluded class represented."""
    rows: list[dict] = []
    event = itertools.count(1)
    for s_index, season in enumerate(ALL_SEASONS):
        for match in range(4):
            match_id = s_index * 100 + match
            for _ in range(10):
                rows.append(_row(match_id, next(event), season))
        # One of each excluded class, plus a row OpenPlay has no xg for.
        rows.append(_row(s_index * 100, next(event), season, is_penalty=True, xg=0.76))
        rows.append(_row(s_index * 100, next(event), season, is_shootout=True))
        rows.append(_row(s_index * 100, next(event), season, is_own_goal=True, xg=None))
        rows.append(_row(s_index * 100, next(event), season, xg=None))
        # A competition outside the project's three leagues.
        rows.append(_row(900 + s_index, next(event), season, comp="ucl"))
    return pd.DataFrame(rows)


def test_load_population_excludes_and_counts(synthetic_shots: pd.DataFrame) -> None:
    df, counts = load_population(shots=synthetic_shots)
    assert counts.kept == len(df)
    assert counts.raw == len(synthetic_shots)
    for col in ("is_penalty", "is_shootout", "is_own_goal"):
        assert not df[col].fillna(False).any()


def test_load_population_counts_each_excluded_class(synthetic_shots: pd.DataFrame) -> None:
    _, counts = load_population(shots=synthetic_shots)
    assert counts.penalties == len(ALL_SEASONS)
    assert counts.shootouts == len(ALL_SEASONS)
    assert counts.own_goals == len(ALL_SEASONS)


def test_load_population_drops_other_competitions(synthetic_shots: pd.DataFrame) -> None:
    df, _ = load_population(shots=synthetic_shots)
    assert set(df.comp) == {"eng"}


def test_load_population_projects_to_needed_columns(synthetic_shots: pd.DataFrame) -> None:
    df, _ = load_population(shots=synthetic_shots)
    assert set(df.columns) == set(KEEP_COLUMNS)


def test_load_population_keeps_null_xg_rows(synthetic_shots: pd.DataFrame) -> None:
    # NULL xg means OpenPlay cannot be scored there; is_goal is still present,
    # so the row trains. compare.comparable_subset owns the denominator.
    df, _ = load_population(shots=synthetic_shots)
    assert df.xg.isna().any()


def test_split_is_disjoint_and_covers(synthetic_shots: pd.DataFrame) -> None:
    df, _ = load_population(shots=synthetic_shots)
    split = split_by_season(df)
    parts = [split.train, split.selection, split.calibration, split.test]
    assert sum(len(p) for p in parts) == len(df)
    keys = [set(zip(p.match_id, p.event_id, p.event_id_sub, strict=True)) for p in parts]
    for first, second in itertools.combinations(keys, 2):
        assert not (first & second)


def test_recency_subset_is_contained_in_train(synthetic_shots: pd.DataFrame) -> None:
    df, _ = load_population(shots=synthetic_shots)
    split = split_by_season(df)
    assert set(split.recency.season) <= set(split.train.season)
    assert len(split.recency) < len(split.train)


def test_split_rejects_a_missing_season(synthetic_shots: pd.DataFrame) -> None:
    # A future OpenPlay release that drops or renames a season must fail loudly
    # rather than silently leaving a split empty.
    df, _ = load_population(shots=synthetic_shots[synthetic_shots.season != "2324"])
    with pytest.raises(MissingSeasonError, match="2324"):
        split_by_season(df)


def test_no_match_spans_two_splits(synthetic_shots: pd.DataFrame) -> None:
    df, _ = load_population(shots=synthetic_shots)
    split = split_by_season(df)
    seen: dict[int, str] = {}
    for name, part in (
        ("train", split.train),
        ("selection", split.selection),
        ("calibration", split.calibration),
        ("test", split.test),
    ):
        for match_id in part.match_id.unique():
            assert seen.setdefault(match_id, name) == name


@pytest.mark.data
def test_real_population_matches_the_measured_figures() -> None:
    df, counts = load_population()
    assert counts.kept == 338_503
    assert counts.own_goals == 1_133
    # Measured and surprising: no shootout shots exist in these three
    # competitions, so the exclusion is a no-op. The report says "0 removed"
    # rather than implying it filtered something.
    assert counts.shootouts == 0
    assert round(float(df.is_goal.mean()), 4) == 0.0968


@pytest.mark.data
def test_real_split_sizes_match_the_measured_figures() -> None:
    df, _ = load_population()
    split = split_by_season(df)
    assert (
        len(split.train),
        len(split.selection),
        len(split.calibration),
        len(split.test),
    ) == (253_550, 29_152, 27_785, 28_016)
