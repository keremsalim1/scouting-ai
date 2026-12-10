"""Shot map unit tests: the pitch specification and the xG encoding.

"Attacking direction correct" is day 15's second acceptance criterion and it
is checked here as a fact about the figure, not as a judgement about how the
picture looks: the pitch is the 0-100 `opta` one that OpenPlay's coordinates
already are, and the goal (x=100) is the top edge.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from mplsoccer import VerticalPitch

from football_ai.scouting.shotmap import (
    PITCH_TYPE,
    marker_area,
    plot_shotmap,
    shot_extent,
)
from football_ai.scouting.xg import (
    Shot,
    XgAnalysis,
    XgReconciliation,
    aggregate,
    simulate,
)


def _shot(**kwargs) -> Shot:
    base = {
        "match_id": 1,
        "minute": 10,
        "x": 90.0,
        "y": 50.0,
        "xg": 0.1,
        "is_goal": False,
        "is_penalty": False,
        "is_on_target": False,
        "is_header": False,
        "is_big_chance": False,
        "is_set_piece": False,
        "body_part": None,
        "play_pattern": None,
        "result": "MissedShots",
        "distance_m": 12.0,
        "opponent": None,
    }
    return Shot(**{**base, **kwargs})


def _analysis(shots: list[Shot]) -> XgAnalysis:
    totals = aggregate(shots)
    probs = [s.xg for s in shots if not s.is_penalty and s.xg is not None]
    simulation = simulate(probs, actual_goals=totals.non_penalty_goals, seed=1)
    return XgAnalysis(
        player_id=1,
        player="Test Oyuncu",
        teams="Test FC",
        comp="eng",
        comp_name="Premier League",
        season="2526",
        season_label="2025/26",
        position_group="FW",
        minutes_played=1800,
        matches=20,
        totals=totals,
        simulation=simulation,
        simulation_unavailable_reason=None if simulation else "şut yok",
        reconciliation=XgReconciliation(
            season_shots=None,
            season_non_penalty_goals=None,
            season_npxg=None,
            shots_diff=None,
            goals_diff=None,
            npxg_diff=None,
            agrees=True,
            note=None,
        ),
        shots=shots,
        regression_note="test",
        limitations=[],
        generated_at=datetime.now(UTC),
    )


class TestPitchSpecification:
    def test_the_pitch_is_the_coordinate_system_openplay_already_uses(self) -> None:
        # Converting to metres, or reaching for the `statsbomb` pitch because
        # it is the common example, puts every shot in the wrong place - and
        # nothing in the numbers would show it.
        dim = VerticalPitch(pitch_type=PITCH_TYPE).dim
        assert (dim.left, dim.right) == (0.0, 100.0)
        assert (dim.bottom, dim.top) == (0.0, 100.0)

    def test_the_goal_is_at_the_top_of_the_half_pitch(self) -> None:
        # Every team attacks x=100 (day 1), so x=100 has to be the far edge.
        # If the halves were swapped the whole map would sit on the border.
        fig = plot_shotmap(_analysis([_shot(x=95.0)]))
        ax = fig.axes[0]
        bottom, top = ax.get_ylim()
        assert top > bottom
        assert top >= 100.0
        assert bottom >= 45.0


class TestMarkerArea:
    def test_area_grows_with_xg(self) -> None:
        assert marker_area(0.05) < marker_area(0.3) < marker_area(0.9)

    def test_an_unknown_xg_is_drawn_at_the_floor_rather_than_dropped(self) -> None:
        # 56 of the season's shots carry no xg. An invisible marker is a
        # different claim than a small one.
        assert marker_area(None) == marker_area(0.0)
        assert marker_area(None) > 0

    def test_values_outside_zero_one_are_clamped_not_scaled(self) -> None:
        assert marker_area(5.0) == marker_area(1.0)
        assert marker_area(-1.0) == marker_area(0.0)


class TestPlotShotmap:
    def test_goals_penalties_and_misses_each_get_their_own_series(self) -> None:
        analysis = _analysis(
            [
                _shot(xg=0.2, is_goal=True, result="Goal"),
                _shot(xg=0.05),
                _shot(xg=0.76, is_penalty=True, is_goal=True, x=88.5),
            ]
        )
        labels = [text.get_text() for text in plot_shotmap(analysis).axes[0].get_legend().texts]
        assert labels == ["Penaltı (1)", "Gol olmadı (1)", "Gol (1)"]

    def test_the_title_carries_the_sample_the_map_is_drawn_from(self) -> None:
        # Same rule as a percentile without its comparison group: the picture
        # is not readable without the count behind it.
        analysis = _analysis([_shot(xg=0.2, is_goal=True), _shot(xg=0.1)])
        title = plot_shotmap(analysis).axes[0].get_title()
        assert "2 penaltı dışı şut" in title
        assert "npxG 0.30" in title

    def test_penalties_can_be_left_off(self) -> None:
        analysis = _analysis([_shot(xg=0.1), _shot(xg=0.76, is_penalty=True)])
        labels = [
            text.get_text()
            for text in plot_shotmap(analysis, include_penalties=False).axes[0].get_legend().texts
        ]
        assert labels == ["Gol olmadı (1)"]

    def test_a_player_with_no_shots_still_draws_a_pitch(self) -> None:
        # Degrade, do not raise: an empty map says "no shots" legibly.
        fig = plot_shotmap(_analysis([]))
        assert fig.axes
        assert "0 penaltı dışı şut" in fig.axes[0].get_title()

    def test_a_shot_without_xg_is_still_plotted(self) -> None:
        analysis = _analysis([_shot(xg=None)])
        labels = [text.get_text() for text in plot_shotmap(analysis).axes[0].get_legend().texts]
        assert labels == ["Gol olmadı (1)"]


class TestShotExtent:
    def test_extent_reports_the_min_and_max(self) -> None:
        assert shot_extent([_shot(x=70.0), _shot(x=95.0)]) == pytest.approx((70.0, 95.0))

    def test_no_shots_collapses_to_the_halfway_line(self) -> None:
        assert shot_extent([]) == (50.0, 50.0)
