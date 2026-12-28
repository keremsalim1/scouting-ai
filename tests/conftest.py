"""Test-wide setup.

Matplotlib's backend is forced to Agg before any test imports pyplot. Without
it matplotlib picks an interactive backend (TkAgg on this machine) and
`plot_radar` tries to open a real window: `tk.Tk(className="matplotlib")`.
That makes the day-7 radar tests fail intermittently depending on whether a
usable desktop context happens to be available, which is a flake that looks
like a code defect.

It belongs here rather than in `football_ai.scouting.radar`: a library should
not force a rendering backend on whoever imports it. Day 12 serves these
figures from FastAPI/Streamlit and will need its own headless-safe choice at
the process entry point, not as an import side effect.

`synthetic_shots` lives here because six day-18 test modules need the same
frame. Day 18's unit tests never read the real parquet: CI has no dataset and
raw parquet never enters git, so a unit test needing real rows could not run
there. Synthetic rows also carry the adversarial cases the real data does not
contain -- a missing season, a shootout shot, an undeclared category level.
"""

from __future__ import annotations

import itertools

import matplotlib
import pandas as pd
import pytest

from football_ai.data.db import use_local_archive

matplotlib.use("Agg", force=True)

# `make test-data` reads the archive directly. Only this path is set, not the
# whole .env: unit tests must not see a real API key.
use_local_archive()

ALL_SEASONS: tuple[str, ...] = (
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

BODY_PARTS = ("Right Foot", "Left Foot", "Head", "Other Body Part")
PLAY_PATTERNS = ("Regular Play", "From Corner", "Set Piece")
SHOT_ZONES = ("Box Centre", "Out Of Box Centre", "Small Box Left")
ASSIST_TYPES: tuple[str | None, ...] = ("pass", "cross", None)


def shot_row(match_id: int, event_id: int, season: str, comp: str = "eng", **over: object) -> dict:
    """One synthetic shot with the real OpenPlay column names."""
    body_part = BODY_PARTS[event_id % 4]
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
        "body_part": body_part,
        "play_pattern": PLAY_PATTERNS[event_id % 3],
        "shot_zone": SHOT_ZONES[event_id % 3],
        "assist_type": ASSIST_TYPES[event_id % 3],
        "is_assisted": event_id % 3 != 2,
        "is_set_piece": event_id % 6 == 0,
        "is_fast_break": False,
        "is_volley": event_id % 11 == 0,
        "is_first_touch": event_id % 4 == 0,
        "is_one_on_one": event_id % 13 == 0,
        "is_individual_play": event_id % 2 == 0,
        # Kept consistent with body_part on purpose: the measured equivalence
        # (is_header == (body_part == "Head") on all 338,503 real rows) is the
        # reason features.py drops is_header, and a fixture that broke it would
        # make that test pass for the wrong reason.
        "is_header": body_part == "Head",
        "x": 80.0 + (event_id % 15),
        "y": 30.0 + (event_id % 40),
        "distance_m": 10.0 + (event_id % 20),
        "visible_angle": 0.2 + (event_id % 10) / 50,
        "xg": 0.05 + (event_id % 17) / 40,
    }
    base.update(over)
    return base


def build_synthetic_shots(per_match: int = 10, matches_per_season: int = 4) -> pd.DataFrame:
    """All 12 seasons, with every excluded class and a NULL-xg row represented."""
    rows: list[dict] = []
    event = itertools.count(1)
    for index, season in enumerate(ALL_SEASONS):
        for match in range(matches_per_season):
            match_id = index * 100 + match
            for _ in range(per_match):
                rows.append(shot_row(match_id, next(event), season))
        rows.append(shot_row(index * 100, next(event), season, is_penalty=True, xg=0.76))
        rows.append(shot_row(index * 100, next(event), season, is_shootout=True))
        rows.append(shot_row(index * 100, next(event), season, is_own_goal=True, xg=None))
        rows.append(shot_row(index * 100, next(event), season, xg=None))
        rows.append(shot_row(900 + index, next(event), season, comp="ucl"))
    return pd.DataFrame(rows)


@pytest.fixture
def synthetic_shots() -> pd.DataFrame:
    return build_synthetic_shots()


@pytest.fixture
def small_split():
    """A synthetic Split big enough to fit on.

    Larger than `synthetic_shots` on purpose: the grid-selection test asserts
    that a 60-tree candidate beats a 1-tree candidate on held-out log loss, and
    on a few hundred rows that comparison is noise rather than evidence.
    """
    from football_ai.ml.xg.data import load_population, split_by_season

    population, _ = load_population(
        shots=build_synthetic_shots(per_match=40, matches_per_season=10)
    )
    return split_by_season(population)


@pytest.fixture(scope="module")
def synthetic_shots_module() -> pd.DataFrame:
    """Module-scoped twin of `synthetic_shots`.

    The pipeline tests fit six models, so building the frame once per module
    rather than once per test keeps the suite's runtime honest.
    """
    return build_synthetic_shots(per_match=25, matches_per_season=6)
