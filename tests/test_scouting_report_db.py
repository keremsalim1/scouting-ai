"""scouting_report() against a real, loaded database.

The schema tests prove an incomplete report cannot be built; these prove the
one built from real data is complete - including for the 651 players the
percentile population excludes, which is day 14's second acceptance criterion.
"""

from __future__ import annotations

import time

import psycopg
import pytest

from football_ai.data.db import connect, readonly_dsn
from football_ai.scouting.profile import PlayerNotFoundError
from football_ai.scouting.render import render_markdown
from football_ai.scouting.report import ScoutingReport, scouting_report
from football_ai.scouting.similarity import SIMILARITY_NOTE

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def ro_conn():
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


def _pick(conn, predicate: str):
    with conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_season "
            f"where {predicate} order by minutes_played desc limit 1"
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip(f"no player matching {predicate}")
    return row


@pytest.fixture
def qualified(ro_conn):
    return _pick(ro_conn, "minutes_played >= 900 and position_group <> 'GK'")


@pytest.fixture
def below_threshold(ro_conn):
    return _pick(ro_conn, "minutes_played between 1 and 899")


@pytest.fixture
def keeper(ro_conn):
    return _pick(ro_conn, "minutes_played >= 900 and position_group = 'GK'")


def test_a_real_report_carries_every_mandatory_section(ro_conn, qualified) -> None:
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season)

    assert report.player and report.teams and report.comp_name and report.season_label
    assert report.position_group and report.position_group_broad
    assert report.minutes_played >= report.min_minutes_threshold
    assert report.qualified is True
    assert report.sample_warning is None
    assert report.matches > 0
    assert report.metrics
    assert report.limitations
    assert report.data_attribution == "openplay (Noah Bair)"
    # The coverage section reads the day 1 validation run; an unvalidated
    # database must say so rather than leave the section blank.
    assert report.coverage.checks or report.coverage.note


def test_every_percentile_in_a_real_report_has_its_population(ro_conn, qualified) -> None:
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season)
    graded = [metric for metric in report.metrics if metric.percentile is not None]
    assert graded, "a qualified player should have at least one ranked metric"
    for metric in graded:
        assert metric.comparison_group_size > 0
        assert metric.comparison_comp
        assert 0 <= metric.percentile <= 100


def test_every_metric_carries_its_definition_and_formula(ro_conn, qualified) -> None:
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season)
    assert all(metric.definition and metric.formula for metric in report.metrics)


def test_similar_profiles_come_with_the_mandatory_note(ro_conn, qualified) -> None:
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season, n_similar=5)
    if report.similarity.unavailable_reason:
        pytest.skip(f"vectors unavailable: {report.similarity.unavailable_reason}")
    assert 1 <= len(report.similarity.profiles) <= 5
    assert report.similarity.note == SIMILARITY_NOTE
    assert report.similarity.comparison_pool_size
    # Day 8: the query player is excluded by player_id, so he cannot be his
    # own nearest neighbour.
    assert all(profile.player_id != player_id for profile in report.similarity.profiles)
    assert [p.rank for p in report.similarity.profiles] == list(
        range(1, len(report.similarity.profiles) + 1)
    )


def test_below_threshold_player_still_gets_a_warned_report(ro_conn, below_threshold) -> None:
    """Day 14's second acceptance criterion, end to end."""
    player_id, comp, season = below_threshold
    report = scouting_report(ro_conn, player_id, comp, season)

    assert report.qualified is False
    assert report.sample_warning, "a sub-threshold report must say the sample is small"
    assert report.metrics, "the raw per-90 values are still reported"
    assert all(metric.percentile is None for metric in report.metrics)
    assert all(metric.comparison_scope == "below_minutes_threshold" for metric in report.metrics)
    # No silent hole where the similarity list would be.
    assert not report.similarity.profiles
    assert report.similarity.unavailable_reason
    assert str(report.min_minutes_threshold) in report.similarity.unavailable_reason
    # The warning is repeated in the limitations, which is the section a
    # reader skips to when deciding whether to trust the numbers.
    assert any(report.sample_warning == line for line in report.limitations)


def test_a_keeper_gets_a_stated_xg_refusal_not_an_empty_section(ro_conn, keeper) -> None:
    player_id, comp, season = keeper
    report = scouting_report(ro_conn, player_id, comp, season)
    assert report.xg.applicable is False
    assert report.xg.reason
    assert "Uygulanmadı" in render_markdown(report)


def test_a_deep_midfielder_still_gets_an_xg_reading(ro_conn) -> None:
    """The first real report got this wrong, so it has a test.

    `shooting` is only in the radar for AM, W and FW (day 7), so a DM's
    profile carries no shot metrics - and the section said "no shot records",
    which is false for a midfielder who shoots. The xG metrics are read
    directly instead, and every number printed must still have its definition
    in the glossary.
    """
    player_id, comp, season = _pick(
        ro_conn, "minutes_played >= 900 and position_group in ('DM', 'CM', 'CB', 'FB')"
    )
    report = scouting_report(ro_conn, player_id, comp, season)
    assert report.xg.applicable is True, report.xg.reason
    assert {metric.key for metric in report.xg.metrics} <= {
        "npxg_per90",
        "non_penalty_goals_per90",
        "goals_minus_npxg",
        "npxg_per_shot",
    }
    text = render_markdown(report)
    for metric in report.xg.metrics:
        assert metric.formula in text, metric.key


def test_the_report_round_trips_through_json(ro_conn, qualified) -> None:
    """The API returns this model, so its JSON has to validate back."""
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season)
    restored = ScoutingReport.model_validate_json(report.model_dump_json())
    assert restored.player == report.player
    assert len(restored.metrics) == len(report.metrics)


def test_an_unknown_player_is_refused(ro_conn) -> None:
    with pytest.raises(PlayerNotFoundError):
        scouting_report(ro_conn, 999_999_999, "eng", "2526")


def test_markdown_of_a_real_report_names_its_numbers_and_their_group(ro_conn, qualified) -> None:
    player_id, comp, season = qualified
    report = scouting_report(ro_conn, player_id, comp, season)
    text = render_markdown(report)
    assert report.player in text
    assert "Grup n" in text
    assert "openplay (Noah Bair)" in text
    assert "Sınırlamalar" in text
    first = report.metrics[0]
    assert first.label in text
    assert first.formula in text


def test_report_assembly_is_fast_enough_to_serve(ro_conn, qualified) -> None:
    """Day 7 held the profile under 1 s; the report adds similarity + coverage."""
    player_id, comp, season = qualified
    started = time.perf_counter()
    scouting_report(ro_conn, player_id, comp, season)
    elapsed = time.perf_counter() - started
    assert elapsed < 3.0, f"report assembly took {elapsed:.2f}s"


def test_an_unknown_position_player_gets_a_report_instead_of_a_crash(ro_conn) -> None:
    """Found by sampling, not by reasoning - and it was a 500, not a gap.

    `position_group = 'UNK'` is a real value for 130 player-seasons (day 3,
    `position_source = 'unknown'`). `POSITION_CATEGORIES[position_group]`
    raised `KeyError` for every one of them, so `player_profile` and
    `GET /players/{id}/profile` failed with a 500 rather than degrading - a
    day 7 defect that one hand-picked test player could never surface.
    """
    player_id, comp, season = _pick(ro_conn, "position_group = 'UNK'")
    report = scouting_report(ro_conn, player_id, comp, season)
    assert report.position_group == "UNK"
    assert report.position_source == "unknown"
    assert report.metrics
    assert report.sample_warning  # all UNK rows are far below the threshold
    assert render_markdown(report)


def test_the_xg_section_carries_the_simulation_behind_its_regression_note(ro_conn) -> None:
    """Day 15 gave the note a number.

    The sentence "a one-season G - xG difference is largely variance" was in
    every report from day 14 with nothing behind it - the one place this
    project made a claim it could not show. `prob_at_least_actual` is that
    claim as a measurement.
    """
    player_id, comp, season = _pick(ro_conn, "season = '2526' and shots >= 40")
    report = scouting_report(ro_conn, player_id, comp, season)
    assert report.xg.applicable
    simulation = report.xg.simulation
    assert simulation is not None
    assert simulation.within_tolerance
    assert simulation.xg_total > 0
    rendered = render_markdown(report)
    assert "Şut simülasyonu" in rendered
    assert "P(≥ gerçekleşen)" in rendered


def test_simulation_numbers_are_part_of_the_evidence_set(ro_conn) -> None:
    # Otherwise the narrative auditor would flag the report's own simulation
    # output as an unsupported number the moment a sentence quoted it.
    from football_ai.scouting.report import evidence_numbers

    player_id, comp, season = _pick(ro_conn, "season = '2526' and shots >= 40")
    report = scouting_report(ro_conn, player_id, comp, season)
    simulation = report.xg.simulation
    assert simulation is not None
    numbers = evidence_numbers(report)
    assert simulation.mean_goals in numbers
    assert simulation.prob_at_least_actual * 100 in numbers
    assert float(simulation.actual_goals) in numbers


def test_a_goalkeeper_report_states_why_there_is_no_simulation(ro_conn) -> None:
    player_id, comp, season = _pick(ro_conn, "season = '2526' and position_group = 'GK'")
    report = scouting_report(ro_conn, player_id, comp, season)
    assert report.xg.applicable is False
    assert report.xg.reason
    assert report.xg.simulation is None
    assert "Uygulanmadı" in render_markdown(report)
