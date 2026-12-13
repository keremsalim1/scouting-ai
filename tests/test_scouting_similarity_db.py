"""similar_players() against a real, loaded database with built vectors."""

from __future__ import annotations

import statistics
import time

import psycopg
import pytest

from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.scouting import similarity as similarity_module
from football_ai.scouting.profile import PlayerNotFoundError
from football_ai.scouting.similarity import (
    PlayerNotQualifiedError,
    StaleVectorsError,
    similar_players,
)

pytestmark = pytest.mark.db


@pytest.fixture
def writable_conn():
    """A rolled-back transaction, so synthetic rows never outlive the test.

    The assertions run on this same connection: a second connection would not
    see uncommitted rows, and committing them would leave the table dirty for
    every later test.
    """
    try:
        connection = connect(etl_dsn())
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no write access: {exc}")
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


def _clone_vector_row(conn, player_id, comp, season, *, new_comp=None, new_season=None):
    """Copy a player's vector rows under a different comp or season.

    Mirrors a real shape the one-season dataset cannot produce: a mid-season
    league change (two rows, same fine position group) and a second season.
    """
    with conn.cursor() as cur:
        cur.execute(
            "insert into football.player_vectors "
            "(comp, season, player_id, position_group, position_group_broad, "
            " weighting, vec, dims, metric_keys, imputed_dims, built_at) "
            "select %s, %s, player_id, position_group, position_group_broad, "
            "       weighting, vec, dims, metric_keys, imputed_dims, built_at "
            "from football.player_vectors "
            "where player_id = %s and comp = %s and season = %s",
            (new_comp or comp, new_season or season, player_id, comp, season),
        )
        return cur.rowcount


@pytest.fixture(scope="module")
def ro_conn():
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


@pytest.fixture
def qualified_player(ro_conn):
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_season "
            "where minutes_played >= 900 and position_group = 'FW' limit 1"
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no qualified FW in the loaded dataset")
    return row


def test_results_share_the_query_players_fine_position(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    result = similar_players(ro_conn, player_id, comp, season, n=10)
    assert len(result.results) == 10
    assert all(r.position_group == result.position_group for r in result.results)
    assert result.comparison_pool_size > 0


def test_similarity_note_and_attribution_are_present(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    result = similar_players(ro_conn, player_id, comp, season)
    assert result.similarity_note == (
        "Benzerlik oyun profilinin benzerliğidir, oyuncu kalitesi değildir."
    )
    assert result.data_attribution == "openplay (Noah Bair)"
    assert result.metric_keys


def test_query_player_is_never_his_own_match(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    result = similar_players(ro_conn, player_id, comp, season, n=25)
    ids = [r.player_id for r in result.results]
    assert player_id not in ids
    assert len(ids) == len(set(ids))


def test_n_larger_than_the_pool_returns_the_whole_pool(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    result = similar_players(ro_conn, player_id, comp, season, n=10_000)
    assert len(result.results) == result.comparison_pool_size


def test_every_weighting_runs(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    for weighting in ("equal", "role", "pca"):
        result = similar_players(ro_conn, player_id, comp, season, weighting=weighting)
        assert result.weighting == weighting
        assert result.results


def test_similarity_is_ordered_descending(ro_conn, qualified_player):
    player_id, comp, season = qualified_player
    scores = [r.similarity for r in similar_players(ro_conn, player_id, comp, season).results]
    assert scores == sorted(scores, reverse=True)


def test_sub_threshold_player_raises(ro_conn):
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_season "
            "where minutes_played < 900 and minutes_played > 0 limit 1"
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no sub-threshold player in the loaded dataset")
    with pytest.raises(PlayerNotQualifiedError):
        similar_players(ro_conn, *row)


def test_unknown_player_raises(ro_conn):
    with pytest.raises(PlayerNotFoundError):
        similar_players(ro_conn, -1, "eng", "2526")


def test_missing_vector_row_raises_rather_than_returning_nothing(
    ro_conn, qualified_player, monkeypatch
):
    player_id, comp, season = qualified_player
    monkeypatch.setattr(similarity_module, "_fetch_vector_row", lambda *a, **k: None)
    with pytest.raises(StaleVectorsError):
        similar_players(ro_conn, player_id, comp, season)


def test_stale_metric_set_raises(ro_conn, qualified_player, monkeypatch):
    player_id, comp, season = qualified_player
    monkeypatch.setattr(
        similarity_module, "vector_feature_keys", lambda *a, **k: ("a_metric_added_later",)
    )
    with pytest.raises(StaleVectorsError):
        similar_players(ro_conn, player_id, comp, season)


def test_changed_min_minutes_threshold_raises(ro_conn, qualified_player, monkeypatch):
    """The threshold decides who is in the population, so changing it changes
    every z-score, mean and PCA basis while leaving the metric key list
    byte-identical. metrics.yaml is runtime authority; the vectors are not."""
    import dataclasses

    from football_ai.metrics import load

    player_id, comp, season = qualified_player
    relaxed = dataclasses.replace(load(), min_minutes=100)
    monkeypatch.setattr(similarity_module, "load_metrics", lambda *a, **k: relaxed)
    with pytest.raises(StaleVectorsError):
        similar_players(ro_conn, player_id, comp, season)


def test_pool_size_counts_players_not_rows(writable_conn, qualified_player):
    """A mid-season league changer has two vector rows. He is one candidate,
    not two — otherwise the reported pool overstates what was searched."""
    player_id, comp, season = qualified_player
    with writable_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_vectors "
            "where position_group = 'FW' and weighting = 'equal' "
            "and player_id <> %s limit 1",
            (player_id,),
        )
        other_id, other_comp, other_season = cur.fetchone()

    before = similar_players(writable_conn, player_id, comp, season).comparison_pool_size
    assert _clone_vector_row(writable_conn, other_id, other_comp, other_season, new_comp="zzz"), (
        "expected the clone to insert rows"
    )
    after = similar_players(writable_conn, player_id, comp, season).comparison_pool_size
    assert after == before


def test_vectors_from_another_season_are_not_candidates(writable_conn, qualified_player):
    """Only one season is loaded today, so a missing season filter is
    invisible. It would not stay invisible."""
    player_id, comp, season = qualified_player
    with writable_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_vectors "
            "where position_group = 'FW' and weighting = 'equal' "
            "and player_id <> %s limit 1",
            (player_id,),
        )
        other_id, other_comp, other_season = cur.fetchone()

    before = similar_players(writable_conn, player_id, comp, season).comparison_pool_size
    assert _clone_vector_row(
        writable_conn, other_id, other_comp, other_season, new_season="2425"
    ), "expected the clone to insert rows"
    result = similar_players(writable_conn, player_id, comp, season, n=10_000)
    assert result.comparison_pool_size == before
    assert len(result.results) == result.comparison_pool_size


def test_unknown_weighting_is_rejected_as_a_bad_argument(ro_conn, qualified_player):
    """A typo must not read as "the table needs rebuilding" - the table is fine."""
    player_id, comp, season = qualified_player
    with pytest.raises(ValueError, match="rol"):
        similar_players(ro_conn, player_id, comp, season, weighting="rol")


def test_every_vector_row_has_a_player_season_row(ro_conn):
    """What makes the dedup-before-join in _fetch_neighbours correct.

    A candidate is deduped inside player_vectors and only then joined to
    player_season, so a vector row with no matching season row would drop that
    candidate from results entirely. That cannot happen while this holds: the
    build derives every row from player_metrics, which derives from
    player_season. Asserting the invariant is the honest test - a synthetic
    orphan row would be testing a state the system cannot reach.
    """
    with ro_conn.cursor() as cur:
        cur.execute(
            "select count(*) from football.player_vectors v "
            "where not exists (select 1 from football.player_season s "
            "  where s.player_id = v.player_id and s.comp = v.comp "
            "    and s.season = v.season)"
        )
        assert cur.fetchone()[0] == 0


def test_position_consistency_excludes_gk_and_covers_every_other_group(ro_conn):
    from eval_similarity import position_consistency

    scores = position_consistency(ro_conn, "equal")
    assert "GK" not in scores
    assert set(scores) == {"CB", "FB", "DM", "CM", "AM", "W", "FW"}
    assert all(0.0 <= v <= 1.0 for v in scores.values())


def test_query_completes_under_200ms(ro_conn, qualified_player):
    """The day 8 criterion, measured on the median of several runs.

    One timed call was a coin flip rather than a measurement. Measured on this
    machine over 30 warm calls: min 110 ms, median 156 ms, p95 219 ms, max
    250 ms - so a single sample fails roughly one run in six, and it failed
    for the first time when day 12 added fourteen tests ahead of it in the
    `-m db` order. Nothing about the query changed.

    The median is what "the query is under 200 ms" actually claims. The tail
    is reported in the assertion message instead of asserted on, because a
    p95 on a laptop sharing a CPU with Docker measures the laptop.
    """
    player_id, comp, season = qualified_player
    similar_players(ro_conn, player_id, comp, season)  # warm

    timings = []
    for _ in range(5):
        start = time.monotonic()
        similar_players(ro_conn, player_id, comp, season)
        timings.append(time.monotonic() - start)

    median = statistics.median(timings)
    assert median < 0.2, f"median {median * 1000:.0f} ms over {timings}"


# ---------------------------------------------------------------------------
# Orphan check (migration 012)
# ---------------------------------------------------------------------------
#
# Migration 012 dropped player_vectors' FK to players because it blocked the
# ETL's TRUNCATE and had broken `make etl` silently since day 8. These two
# tests are what replaces the constraint, and the second one is the point: a
# checker that can only ever return zero is indistinguishable from one that
# never ran (D-042), so it gets a deliberately dangling row.


def test_no_orphan_vectors_in_the_real_table(writable_conn):
    assert similarity_module.count_orphan_vectors(writable_conn) == 0


def test_orphan_check_counts_a_deliberately_dangling_player_id(writable_conn):
    """Rolled back, so the broken row never outlives this test."""
    with writable_conn.cursor() as cur:
        cur.execute("select max(player_id) + 1000 from football.players")
        missing_id = cur.fetchone()[0]
        # Columns named explicitly: `built_at` sits between `imputed_dims` and
        # `min_minutes` and is NOT NULL with no default, so a positional
        # `insert ... select` lands min_minutes in built_at and then fails on
        # the real min_minutes - measured, not guessed.
        cur.execute(
            """
            insert into football.player_vectors
                (comp, season, player_id, position_group, position_group_broad,
                 weighting, vec, dims, metric_keys, imputed_dims, built_at,
                 min_minutes)
            select comp, season, %s, position_group, position_group_broad,
                   weighting, vec, dims, metric_keys, imputed_dims, built_at,
                   min_minutes
            from football.player_vectors
            limit 1
            """,
            (missing_id,),
        )

    assert similarity_module.count_orphan_vectors(writable_conn) == 1
