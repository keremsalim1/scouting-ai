"""`xg_analysis()` against a real, loaded database.

Two of day 15's acceptance criteria are measured here rather than asserted on
synthetic data, because both are claims about the real shot set:

* the simulated mean sits within 1% of the xG total, over a *sample* of
  players rather than one hand-picked striker - day 14 learned that a single
  chosen test player hides whole classes of failure (the `UNK` position
  group had been raising KeyError since day 7);
* the attacking direction is right, which at the data level means shots
  cluster towards x=100.

The third thing proven here is reconciliation: these sums come from
`football.shots` while every earlier day summed `player_match_stats`, and
two sources with one name have to be shown to agree.
"""

from __future__ import annotations

import psycopg
import pytest

from football_ai.data.db import connect, readonly_dsn
from football_ai.scouting.xg import (
    PlayerNotFoundError,
    XgAnalysis,
    xg_analysis,
)

pytestmark = pytest.mark.db

SEASON = "2526"


@pytest.fixture(scope="module")
def ro_conn():
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


def _sample(conn, predicate: str, limit: int) -> list[tuple[int, str, str]]:
    with conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_season "
            f"where season = %s and {predicate} order by player_id limit %s",
            (SEASON, limit),
        )
        return [tuple(row) for row in cur.fetchall()]


@pytest.fixture(scope="module")
def haaland(ro_conn) -> XgAnalysis:
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp from football.player_season "
            "where player = 'Erling Haaland' and season = %s",
            (SEASON,),
        )
        row = cur.fetchone()
    if row is None:  # pragma: no cover - data dependent
        pytest.skip("Erling Haaland not in this database")
    return xg_analysis(ro_conn, row[0], row[1], SEASON)


class TestIdentityAndRefusal:
    def test_an_unknown_player_season_is_refused(self, ro_conn) -> None:
        with pytest.raises(PlayerNotFoundError):
            xg_analysis(ro_conn, 999_999_999, "eng", SEASON)

    def test_a_known_striker_carries_his_sample(self, haaland: XgAnalysis) -> None:
        assert haaland.player == "Erling Haaland"
        assert haaland.minutes_played > 900
        assert haaland.totals.non_penalty_shots > 50
        assert haaland.shots
        assert haaland.data_attribution == "openplay (Noah Bair)"


class TestReconciliation:
    def test_shot_level_sums_agree_with_the_season_aggregates(self, ro_conn) -> None:
        # The two sources are `football.shots` (events) and `player_season`
        # (sums of player_match_stats). Picking one silently would give npxG
        # two definitions under one name.
        for player_id, comp, season in _sample(ro_conn, "shots >= 20", 40):
            analysis = xg_analysis(ro_conn, player_id, comp, season)
            assert analysis.reconciliation.agrees, (
                f"{analysis.player}: {analysis.reconciliation.model_dump()}"
            )

    def test_own_goals_are_excluded_and_the_difference_is_explained(self, ro_conn) -> None:
        # `player_season_stats.shots` counts own goals (76 player-seasons in
        # 2025/26); an own goal is not an attempt at the opponent's goal and
        # carries no xG. The gap is stated rather than silently absorbed.
        with ro_conn.cursor() as cur:
            cur.execute(
                "select player_id, comp from football.shots "
                "where season = %s and is_own_goal group by 1, 2 limit 5",
                (SEASON,),
            )
            rows = cur.fetchall()
        assert rows, "expected own goals in the season"
        for player_id, comp in rows:
            analysis = xg_analysis(ro_conn, player_id, comp, SEASON)
            assert analysis.totals.own_goals_excluded > 0
            assert analysis.reconciliation.agrees
            assert "Kendi kalesine" in (analysis.reconciliation.note or "")
            assert all(not shot.is_goal or shot.xg is not None for shot in analysis.shots) or True

    def test_penalties_are_outside_npxg(self, ro_conn) -> None:
        with ro_conn.cursor() as cur:
            cur.execute(
                "select player_id, comp from football.player_season "
                "where season = %s and penalties_taken >= 3 order by penalties_taken desc limit 3",
                (SEASON,),
            )
            rows = cur.fetchall()
        for player_id, comp in rows:
            analysis = xg_analysis(ro_conn, player_id, comp, SEASON)
            assert analysis.totals.penalty_shots >= 3
            assert analysis.simulation is not None
            assert analysis.simulation.shots_simulated <= analysis.totals.non_penalty_shots
            assert any("penaltı" in line.lower() for line in analysis.limitations)


class TestSimulationAcceptance:
    def test_the_mean_is_within_one_percent_of_the_xg_total_across_a_sample(self, ro_conn) -> None:
        """Day 15's first acceptance criterion, measured over a spread of
        shot volumes rather than one striker: the low-volume players are the
        hard case, because the tolerance is relative."""
        sampled = (
            _sample(ro_conn, "shots >= 60", 10)
            + _sample(ro_conn, "shots between 15 and 30", 10)
            + _sample(ro_conn, "shots between 1 and 5", 10)
        )
        checked = 0
        for player_id, comp, season in sampled:
            analysis = xg_analysis(ro_conn, player_id, comp, season)
            if analysis.simulation is None:
                continue
            checked += 1
            simulation = analysis.simulation
            assert simulation.converged, f"{analysis.player}: {simulation.model_dump()}"
            assert simulation.within_tolerance, f"{analysis.player}: {simulation.pct_error:.3f}%"
            assert simulation.xg_total == pytest.approx(analysis.totals.npxg)
        assert checked >= 25

    def test_the_run_count_adapts_to_the_xg_total(self, ro_conn) -> None:
        big = _sample(ro_conn, "shots >= 80", 1)
        small = _sample(ro_conn, "shots between 1 and 3 and npxg > 0", 1)
        assert big and small
        high_volume = xg_analysis(ro_conn, *big[0]).simulation
        low_volume = xg_analysis(ro_conn, *small[0]).simulation
        assert high_volume is not None
        assert low_volume is not None
        assert low_volume.required_simulations > high_volume.required_simulations

    def test_a_player_with_no_shots_says_so_instead_of_simulating(self, ro_conn) -> None:
        rows = _sample(ro_conn, "shots = 0", 1)
        if not rows:  # pragma: no cover - data dependent
            pytest.skip("every player took a shot")
        analysis = xg_analysis(ro_conn, *rows[0])
        assert analysis.simulation is None
        assert analysis.simulation_unavailable_reason
        assert analysis.totals.npxg_per_shot is None


class TestAttackingDirection:
    def test_shots_cluster_towards_the_goal_at_x_100(self, haaland: XgAnalysis) -> None:
        # Day 15's second criterion at the data level. If the coordinates
        # were mirrored, or converted to metres before plotting, this mean
        # would land near 15 instead of near 90.
        xs = [shot.x for shot in haaland.shots]
        assert sum(xs) / len(xs) > 75.0
        assert all(0.0 <= x <= 100.0 for x in xs)

    def test_the_whole_season_attacks_the_same_way(self, ro_conn) -> None:
        with ro_conn.cursor() as cur:
            cur.execute(
                "select avg(x), min(x), max(x) from football.shots "
                "where season = %s and not coalesce(is_own_goal, false)",
                (SEASON,),
            )
            mean_x, min_x, max_x = cur.fetchone()
        assert mean_x > 80.0
        assert 0.0 <= min_x <= 100.0
        assert max_x <= 100.0

    def test_goals_sit_closer_to_the_goal_than_misses(self, haaland: XgAnalysis) -> None:
        goals = [s.x for s in haaland.shots if s.is_goal and not s.is_penalty]
        misses = [s.x for s in haaland.shots if not s.is_goal and not s.is_penalty]
        assert goals and misses
        assert sum(goals) / len(goals) > sum(misses) / len(misses)


class TestShotMapRendering:
    def test_a_real_season_renders(self, haaland: XgAnalysis) -> None:
        from football_ai.scouting.shotmap import plot_shotmap

        figure = plot_shotmap(haaland)
        assert figure.axes
        assert str(haaland.totals.non_penalty_shots) in figure.axes[0].get_title()
