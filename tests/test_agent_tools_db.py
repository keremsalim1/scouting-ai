"""The tool handlers against the real, loaded database.

What is real: Postgres, both privilege levels, the 2025/26 data, the built
vectors. What is stubbed: the LLM behind `sql_query` and the embedding models
behind `methodology_search` - their output quality is measured by
`make eval-sql` and `make eval-rag`, and paying for it again here would make
the suite depend on a provider's uptime.

Player ids and names are discovered from the data. The ETL is a full reload,
so a hardcoded name is a test that breaks when the dataset is rebuilt for
reasons that have nothing to do with the agent.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import psycopg
import pytest

from football_ai.agents import tools as tool_layer
from football_ai.agents.config import load as load_agent_config
from football_ai.agents.tools import ToolContext, ToolError
from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.sql_agent import generate

pytestmark = pytest.mark.db


class StubSqlClient:
    """Returns one fixed SELECT, so the guard, the role and the rows are real."""

    def __init__(self, sql: str) -> None:
        self.sql = sql
        self.prompts: list[str] = []

    def complete(self, system: str, user: str) -> str:
        self.prompts.append(user)
        return self.sql


def stub_embed(texts: list[str]) -> np.ndarray:
    vec = np.zeros((len(texts), 1024), dtype=np.float32)
    vec[:, 0] = 1.0
    return vec


def stub_rerank(query: str, passages: list[str]) -> np.ndarray:
    return np.linspace(0.9, 0.6, num=len(passages), dtype=np.float32)


@pytest.fixture(scope="module")
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def catalog_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(etl_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no owner access: {exc}")
    yield connection
    connection.close()


@pytest.fixture
def ctx(ro_conn: psycopg.Connection, catalog_conn: psycopg.Connection) -> ToolContext:
    return ToolContext(
        read_conn=ro_conn,
        catalog_conn=catalog_conn,
        season="2526",
        config=load_agent_config(),
        embed_fn=stub_embed,
        rerank_fn=stub_rerank,
    )


@pytest.fixture(scope="module")
def qualified(ro_conn: psycopg.Connection) -> tuple[int, str, str]:
    """A player with 900+ minutes, a role vector, and a name unique in the data."""
    with ro_conn.cursor() as cur:
        cur.execute(
            """
            select s.player_id, s.player, s.comp
            from football.player_season s
            join football.player_vectors v
                 on (v.player_id, v.comp, v.season) = (s.player_id, s.comp, s.season)
                and v.weighting = 'role'
            where s.minutes_played >= 900
              and s.season = '2526'
              and 1 = (select count(*) from football.player_season o
                       where o.season = s.season and o.player = s.player)
            limit 1
            """
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no qualified player with a role vector; run `make build-vectors`")
    return row


@pytest.fixture(scope="module")
def sub_threshold(ro_conn: psycopg.Connection) -> tuple[int, str, str]:
    with ro_conn.cursor() as cur:
        cur.execute(
            """
            select player_id, player, comp from football.player_season
            where minutes_played between 1 and 899 and season = '2526'
              and 1 = (select count(*) from football.player_season o
                       where o.season = '2526' and o.player = player_season.player)
            limit 1
            """
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no sub-threshold player in the loaded dataset")
    return row


# -- resolution -------------------------------------------------------------


def test_a_unique_name_resolves(ctx: ToolContext, qualified: tuple[int, str, str]) -> None:
    player_id, name, comp = qualified
    assert tool_layer.resolve_player(ctx, name)["player_id"] == player_id
    assert tool_layer.resolve_player(ctx, name, comp)["player_id"] == player_id


def test_a_numeric_id_resolves(ctx: ToolContext, qualified: tuple[int, str, str]) -> None:
    player_id, name, _comp = qualified
    assert tool_layer.resolve_player(ctx, str(player_id))["player"] == name


def test_an_unknown_name_is_refused_with_advice(ctx: ToolContext) -> None:
    with pytest.raises(ToolError, match="no player matching"):
        tool_layer.resolve_player(ctx, "Zzyzx Nonexistentov")


def test_an_unknown_id_is_refused(ctx: ToolContext) -> None:
    with pytest.raises(ToolError, match="no player with id"):
        tool_layer.resolve_player(ctx, "99999999")


def test_an_ambiguous_prefix_is_refused_with_the_candidates(ctx: ToolContext) -> None:
    """Refusing beats choosing.

    Resolving a prefix to the highest-minutes row would put the wrong
    player's numbers under the right player's name, and no later check in the
    pipeline would catch it.
    """
    with ctx.read_conn.cursor() as cur:
        # A two-letter fragment that more than one player's name contains.
        cur.execute(
            """
            select substring(player, 1, 2) as frag
            from football.player_season
            where season = '2526'
            group by 1
            having count(distinct player_id) > 1
            limit 1
            """
        )
        row = cur.fetchone()
    if row is None:  # pragma: no cover - the real dataset has many
        pytest.skip("no ambiguous name fragment in the dataset")

    with pytest.raises(ToolError, match="matches more than one player-season"):
        tool_layer.resolve_player(ctx, row[0])


def test_an_exact_full_name_beats_a_substring_match(ctx: ToolContext) -> None:
    """ "Rodri" must not be ambiguous merely because "Rodrigo" exists."""
    with ctx.read_conn.cursor() as cur:
        cur.execute(
            """
            select a.player, a.player_id
            from football.player_season a
            where a.season = '2526'
              and exists (
                select 1 from football.player_season b
                where b.season = '2526' and b.player <> a.player
                  and b.player ilike '%' || a.player || '%'
              )
              and 1 = (select count(*) from football.player_season c
                       where c.season = '2526' and c.player = a.player)
            limit 1
            """
        )
        row = cur.fetchone()
    if row is None:  # pragma: no cover - dataset dependent
        pytest.skip("no name that is a substring of another name")

    name, player_id = row
    assert tool_layer.resolve_player(ctx, name)["player_id"] == player_id


# -- player_profile ---------------------------------------------------------


def test_profile_returns_percentiles_with_their_group_size(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    _player_id, name, _comp = qualified
    payload = json.loads(tool_layer.call_tool(ctx, "player_profile", {"player": name}))

    assert payload["player"] == name
    assert payload["minutes_played"] >= 900
    assert payload["sample_warning"] is None
    assert payload["min_minutes_threshold"] == 900
    assert payload["categories"], "a qualified player must have metrics"
    # A percentile without its comparison group size is not reportable
    # (CLAUDE.md), so every metric has to carry one.
    for category in payload["categories"]:
        for metric in category["metrics"]:
            assert "percentile" in metric
            assert metric["comparison_group_size"] >= 0
    assert payload["data_attribution"] == "openplay (Noah Bair)"
    assert "100" in payload["percentile_note"]


def test_profile_of_a_sub_threshold_player_carries_the_warning(
    ctx: ToolContext, sub_threshold: tuple[int, str, str]
) -> None:
    # Day 7's rule: a player under 900 minutes still gets a full profile, with
    # null percentiles and an explicit warning - never a silently empty one.
    _player_id, name, _comp = sub_threshold
    payload = json.loads(tool_layer.call_tool(ctx, "player_profile", {"player": name}))

    assert payload["minutes_played"] < 900
    assert payload["sample_warning"]
    percentiles = [
        metric["percentile"] for category in payload["categories"] for metric in category["metrics"]
    ]
    assert percentiles and all(value is None for value in percentiles)


def test_profile_can_be_narrowed_to_one_category(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    _player_id, name, _comp = qualified
    payload = json.loads(
        tool_layer.call_tool(ctx, "player_profile", {"player": name, "categories": "passing"})
    )
    assert [category["category"] for category in payload["categories"]] == ["passing"]


def test_an_unknown_category_is_refused_with_the_available_list(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    _player_id, name, _comp = qualified
    with pytest.raises(ToolError, match="unknown metric categories"):
        tool_layer.call_tool(ctx, "player_profile", {"player": name, "categories": "dribbling"})


# -- similar_players --------------------------------------------------------


def test_similar_players_carries_the_mandatory_note(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    player_id, name, _comp = qualified
    payload = json.loads(tool_layer.call_tool(ctx, "similar_players", {"player": name, "n": 5}))

    assert payload["weighting"] == "role"
    assert len(payload["results"]) <= 5
    assert payload["comparison_pool_size"] > 0
    assert payload["metric_keys"], "provenance: which metrics built the vector"
    assert payload["similarity_note"] == (
        "Benzerlik oyun profilinin benzerliğidir, oyuncu kalitesi değildir."
    )
    # The query player must not be their own nearest neighbour.
    assert all(hit["player_id"] != player_id for hit in payload["results"])


def test_similar_players_uses_the_configured_default_n(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    _player_id, name, _comp = qualified
    payload = json.loads(tool_layer.call_tool(ctx, "similar_players", {"player": name}))
    assert len(payload["results"]) == load_agent_config().similar_default_n


def test_similar_players_refuses_below_the_minutes_threshold(
    ctx: ToolContext, sub_threshold: tuple[int, str, str]
) -> None:
    # The reason has to reach the user: day 8 refuses because per-90 rates
    # from a 200-minute sample are noise, not because the player is unknown.
    _player_id, name, _comp = sub_threshold
    with pytest.raises(ToolError, match="below the 900-minute threshold"):
        tool_layer.call_tool(ctx, "similar_players", {"player": name})


# -- sql_query --------------------------------------------------------------


def test_sql_query_runs_the_guarded_select_and_returns_rows(ctx: ToolContext) -> None:
    ctx.sql_client = StubSqlClient(
        "select player, minutes_played from player_season "
        "where season = '2526' order by minutes_played desc limit 3"
    )
    payload = json.loads(tool_layer.call_tool(ctx, "sql_query", {"question": "en çok oynayanlar?"}))

    assert payload["columns"] == ["player", "minutes_played"]
    assert payload["row_count"] == 3
    assert payload["row_limit"] == load_agent_config().max_sql_rows
    assert payload["repairs_used"] == 0


def test_sql_query_refuses_what_the_guard_refuses(ctx: ToolContext) -> None:
    """The guard is the first line; the read-only role is the one that holds.

    The refusal is handed to the model as text, because a model that is told
    why can ask a different question, while one that gets silence asks the
    same thing again.
    """
    ctx.sql_client = StubSqlClient("delete from players")
    with pytest.raises(ToolError, match="no usable SQL"):
        tool_layer.call_tool(ctx, "sql_query", {"question": "hepsini sil"})


def test_sql_query_separates_a_provider_failure_from_a_bad_question(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Day 6's signal: an empty `attempts` list means no answer ever arrived,
    # so blaming the user's question would send them after a prompt bug that
    # does not exist.
    def fail(*_args: object, **_kwargs: object) -> generate.SqlResult:
        return generate.SqlResult(ok=False, question="q", error="503 overloaded")

    monkeypatch.setattr(generate, "text_to_sql", fail)
    with pytest.raises(ToolError, match="failed before any SQL was produced"):
        tool_layer.call_tool(ctx, "sql_query", {"question": "kaç gol?"})


def test_sql_query_reports_sql_postgres_refuses_after_the_guard(ctx: ToolContext) -> None:
    # Guard-clean but wrong: a column that does not exist. That is a bad
    # question-to-SQL mapping, and the reason belongs in the transcript.
    ctx.sql_client = StubSqlClient("select no_such_column from player_season limit 1")
    with pytest.raises(ToolError, match="Postgres refused it"):
        tool_layer.call_tool(ctx, "sql_query", {"question": "olmayan kolon"})


# -- methodology_search -----------------------------------------------------


def test_methodology_search_returns_cited_passages(ctx: ToolContext) -> None:
    payload = json.loads(
        tool_layer.call_tool(ctx, "methodology_search", {"query": "per-90 nasıl hesaplanır?"})
    )
    assert payload["mode"] == "hybrid_rerank"
    assert payload["abstained"] is False
    assert payload["passages"]
    for passage in payload["passages"]:
        # Citation is a schema guarantee (`not null` in kb_chunks), and the
        # agent's answer has to name the source, so it is asserted here.
        assert passage["source"].strip()
        assert passage["title"].strip()
        assert passage["content"].strip()


def test_methodology_search_reports_abstention_as_a_result(ctx: ToolContext) -> None:
    # Abstention is day 10's measured correct behaviour, not an error. The
    # agent is told it abstained so it can say "the knowledge base does not
    # cover this" instead of writing prose from the nearest neighbours.
    ctx.rerank_fn = lambda query, passages: np.zeros(len(passages), dtype=np.float32)
    payload = json.loads(
        tool_layer.call_tool(ctx, "methodology_search", {"query": "transfer bedeli ne kadar?"})
    )
    assert payload["abstained"] is True
    assert payload["passages"] == []
    assert "Bilgi tabanında" in payload["abstain_reason"]


# -- xg_analysis ------------------------------------------------------------


def test_xg_analysis_returns_totals_and_the_simulated_distribution(
    ctx: ToolContext, ro_conn: psycopg.Connection
) -> None:
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player from football.player_season "
            "where season = '2526' and shots >= 60 "
            "  and 1 = (select count(*) from football.player_season o "
            "           where o.season = '2526' and o.player = player_season.player) "
            "order by shots desc limit 1"
        )
        name = cur.fetchone()[0]

    payload = json.loads(tool_layer.call_tool(ctx, "xg_analysis", {"player": name}))
    totals = payload["totals"]
    assert totals["non_penalty_shots"] >= 40
    assert totals["npxg"] > 0
    # Penalties never touch the npxG side of any figure.
    assert totals["goals_minus_npxg"] == pytest.approx(
        totals["non_penalty_goals"] - totals["npxg"], abs=1e-6
    )
    simulation = payload["simulation"]
    assert simulation["within_tolerance"] is True
    assert simulation["converged"] is True
    assert 0.0 <= simulation["prob_at_least_actual"] <= 1.0
    # The two sources of npxG have to be shown to agree, not assumed to.
    assert payload["reconciliation"]["agrees"] is True
    assert payload["data_attribution"] == "openplay (Noah Bair)"


def test_xg_analysis_does_not_spend_the_budget_on_shot_coordinates(
    ctx: ToolContext, qualified: tuple[int, str, str]
) -> None:
    # The shots exist for the map, not for the model: a hundred rows of
    # coordinates would crowd out the question itself.
    payload = json.loads(tool_layer.call_tool(ctx, "xg_analysis", {"player": qualified[1]}))
    assert "shots" not in payload


def test_xg_analysis_accepts_a_player_below_the_minutes_threshold(
    ctx: ToolContext, ro_conn: psycopg.Connection
) -> None:
    # Unlike similar_players, which refuses: every number here is a raw sum
    # over shots actually taken, and the simulation reports its own
    # uncertainty rather than needing to be withheld.
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player_id from football.player_season "
            "where season = '2526' and minutes_played < 900 and shots between 3 and 10 limit 1"
        )
        row = cur.fetchone()
    if row is None:  # pragma: no cover - data dependent
        pytest.skip("no low-minutes shooter in this database")
    payload = json.loads(tool_layer.call_tool(ctx, "xg_analysis", {"player": str(row[0])}))
    assert payload["minutes_played"] < 900
    assert payload["simulation"] is not None


def test_xg_analysis_refuses_an_ambiguous_name(ctx: ToolContext) -> None:
    with pytest.raises(ToolError, match="more than one player-season"):
        tool_layer.call_tool(ctx, "xg_analysis", {"player": "Rodrigo"})


# -- make_chart -------------------------------------------------------------


def test_make_chart_writes_a_shotmap_and_returns_its_path(
    ctx: ToolContext, qualified: tuple[int, str, str], tmp_path
) -> None:
    ctx.chart_dir = tmp_path
    payload = json.loads(
        tool_layer.call_tool(ctx, "make_chart", {"player": qualified[1], "chart": "shotmap"})
    )
    written = tmp_path / Path(payload["path"]).name
    assert written.exists()
    assert written.stat().st_size > 0
    assert payload["chart"] == "shotmap"
    # The model cannot see the image, so the result says so in words rather
    # than letting it describe a picture it never received.
    assert "not visible" in payload["note"]
    assert "goal is at the top" in payload["shows"]


def test_make_chart_draws_the_radar_too(
    ctx: ToolContext, qualified: tuple[int, str, str], tmp_path
) -> None:
    ctx.chart_dir = tmp_path
    payload = json.loads(
        tool_layer.call_tool(ctx, "make_chart", {"player": qualified[1], "chart": "radar"})
    )
    assert Path(payload["path"]).exists()
    assert payload["chart"] == "radar"


def test_make_chart_defaults_to_the_shot_map(
    ctx: ToolContext, qualified: tuple[int, str, str], tmp_path
) -> None:
    ctx.chart_dir = tmp_path
    payload = json.loads(tool_layer.call_tool(ctx, "make_chart", {"player": qualified[1]}))
    assert payload["chart"] == "shotmap"
