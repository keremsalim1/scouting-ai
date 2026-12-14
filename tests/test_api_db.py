"""End-to-end: the API against the real, loaded database.

What is real here and what is not:

* **Real:** Postgres, the loaded 2025/26 data, the built vectors, the ingested
  corpus, both privilege levels, and the whole FastAPI stack including
  serialisation. A response that cannot be serialised is a bug the unit tests
  cannot see, because they hand back hand-built models.
* **Stubbed:** the LLM and the two embedding models. CI has no API key and no
  2.8 GB of weights, and the quality of what they produce is measured by
  `make eval-sql` and `make eval-rag` - repeating it here would pay for the
  same measurement twice and make the suite depend on a provider's uptime.

Player ids are discovered from the data rather than written down: the ETL is a
full reload, and a hardcoded id is a test that fails when the dataset is
rebuilt for reasons that have nothing to do with the API.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import ClassVar

import numpy as np
import psycopg
import pytest
from fastapi.testclient import TestClient

from football_ai.api import deps
from football_ai.api.app import create_app
from football_ai.api.security import API_KEY_HEADER, SecuritySettings
from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.sql_agent import generate

pytestmark = pytest.mark.db

# Day 9's floor was 25 chunks and the real corpus is 50. Fewer means another
# db test left its two-row fixture behind; the fix is `make ingest-kb`.
_MIN_REAL_CHUNKS = 25


class StubEmbedder:
    """A deterministic unit vector, so dense search runs without bge-m3.

    The ranking it produces is arbitrary - that is fine. These tests assert
    that the endpoint wires the corpus, the schema and the response model
    together, not that retrieval is any good; day 11 owns that number.
    """

    def embed(self, texts: list[str]) -> np.ndarray:
        vec = np.zeros((len(texts), 1024), dtype=np.float32)
        vec[:, 0] = 1.0
        return vec


class StubModels:
    def __init__(self) -> None:
        from football_ai.rag.config import load as load_rag_config

        self.rag_config = load_rag_config()
        self.embedder_loaded = True
        self.reranker_loaded = True

    def embed_fn(self):
        return StubEmbedder().embed

    def rerank_fn(self):
        # Descending scores above the abstain threshold: every passage is
        # "relevant" so the endpoint returns rows and the serialisation of a
        # populated result gets exercised.
        return lambda query, passages: np.linspace(0.9, 0.6, num=len(passages), dtype=np.float32)


@pytest.fixture(scope="module")
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def client() -> Iterator[TestClient]:
    try:
        connect(readonly_dsn(), autocommit=True).close()
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")

    settings = SecuritySettings(api_key="test-api-key")
    app = create_app(security=settings)
    app.dependency_overrides[deps.models] = StubModels
    with TestClient(app, headers={API_KEY_HEADER: settings.api_key}) as test_client:
        yield test_client


@pytest.fixture(scope="module")
def qualified(ro_conn: psycopg.Connection) -> tuple[int, str, str]:
    with ro_conn.cursor() as cur:
        cur.execute(
            "select v.player_id, v.comp, v.season from football.player_vectors v "
            "join football.player_season s using (player_id, comp, season) "
            "where v.weighting = 'role' and s.minutes_played >= 900 limit 1"
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no player with a role vector; run `make build-vectors`")
    return row


@pytest.fixture(scope="module")
def sub_threshold(ro_conn: psycopg.Connection) -> tuple[int, str, str]:
    with ro_conn.cursor() as cur:
        cur.execute(
            "select player_id, comp, season from football.player_season "
            "where minutes_played between 1 and 899 limit 1"
        )
        row = cur.fetchone()
    if row is None:
        pytest.skip("no sub-threshold player in the loaded dataset")
    return row


def test_health_sees_the_loaded_database(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["database"] == "ok"
    assert body["vectors"] > 0
    assert body["corpus_chunks"] >= _MIN_REAL_CHUNKS
    assert body["status"] == "ok"


def test_player_search_finds_a_real_player(
    client: TestClient, qualified: tuple[int, str, str]
) -> None:
    player_id, comp, season = qualified
    name = client.get(
        f"/players/{player_id}/profile", params={"comp": comp, "season": season}
    ).json()["player"]

    hits = client.get("/players", params={"q": name[:4], "comp": comp}).json()
    assert any(hit["player_id"] == player_id for hit in hits)
    assert all(hit["comp"] == comp for hit in hits)
    assert all(hit["season"] == season for hit in hits)
    # qualified is derived from the live threshold, not hardcoded: it is what
    # tells the caller which rows will come back with null percentiles.
    assert all(hit["qualified"] == (hit["minutes_played"] >= 900) for hit in hits)


def test_player_search_returns_one_row_per_player_and_competition(
    client: TestClient,
) -> None:
    """One row per (player, competition), not per club.

    `player_season`, not `player_season_club`: a player who changed clubs
    inside one league must appear once, which is the duplicate day 3 split
    the views to avoid (D-014). A player who changed *league* mid-season
    legitimately has two rows, so the key is (player_id, comp) and not
    player_id alone - asserting the latter would be asserting a bug.
    """
    hits = client.get("/players", params={"q": "ar", "limit": 100}).json()
    assert hits, "no player name contains 'ar'; the dataset is not loaded"
    keys = [(hit["player_id"], hit["comp"]) for hit in hits]
    assert len(keys) == len(set(keys))


def test_player_search_needs_two_characters(client: TestClient) -> None:
    assert client.get("/players", params={"q": "a"}).status_code == 422


def test_profile_end_to_end(client: TestClient, qualified: tuple[int, str, str]) -> None:
    player_id, comp, season = qualified
    response = client.get(f"/players/{player_id}/profile", params={"comp": comp, "season": season})
    assert response.status_code == 200
    body = response.json()
    # The mandatory context from CLAUDE.md: a report must be able to say who,
    # where, on how much football, and against whom.
    assert body["player"]
    assert body["minutes_played"] >= 900
    assert body["position_group"]
    assert body["comp"] == comp
    assert body["data_attribution"] == "openplay (Noah Bair)"
    percentiles = [
        metric
        for category in body["categories"]
        for metric in category["metrics"]
        if metric["percentile"] is not None
    ]
    assert percentiles, "a qualified player must get at least one percentile"
    assert all(metric["comparison_group_size"] > 0 for metric in percentiles)


def test_sub_threshold_player_still_gets_a_profile_with_a_warning(
    client: TestClient, sub_threshold: tuple[int, str, str]
) -> None:
    player_id, comp, season = sub_threshold
    body = client.get(
        f"/players/{player_id}/profile", params={"comp": comp, "season": season}
    ).json()
    assert body["minutes_played"] < 900
    assert body["sample_warning"]
    scopes = {
        metric["comparison_scope"]
        for category in body["categories"]
        for metric in category["metrics"]
    }
    assert scopes <= {"below_minutes_threshold"}


def test_unknown_player_is_404_against_real_data(client: TestClient) -> None:
    response = client.get("/players/99999999/profile", params={"comp": "Premier League"})
    assert response.status_code == 404


def test_similar_end_to_end(client: TestClient, qualified: tuple[int, str, str]) -> None:
    player_id, comp, season = qualified
    response = client.get(
        f"/players/{player_id}/similar",
        params={"comp": comp, "season": season, "n": 5, "weighting": "role"},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) == 5
    # The query player must not come back as its own nearest neighbour, and a
    # player who changed clubs mid-season must not appear twice (D-032).
    returned = [row["player_id"] for row in body["results"]]
    assert player_id not in returned
    assert len(returned) == len(set(returned))
    assert body["results"] == sorted(body["results"], key=lambda r: -r["similarity"])
    assert body["comparison_pool_size"] > 0
    assert body["metric_keys"]
    assert "oyuncu kalitesi değildir" in body["similarity_note"]


def test_similar_refuses_a_sub_threshold_player(
    client: TestClient, sub_threshold: tuple[int, str, str]
) -> None:
    player_id, comp, season = sub_threshold
    response = client.get(f"/players/{player_id}/similar", params={"comp": comp, "season": season})
    assert response.status_code == 422
    assert "900" in response.json()["detail"]


def test_xg_endpoint_returns_shots_as_data_not_as_a_picture(
    client: TestClient, qualified: tuple[int, str, str]
) -> None:
    """Day 15's endpoint. The shots are the payload, so the UI can draw them.

    A `/shotmap.png` endpoint would have moved the drawing rules behind the
    transport; the radar already works the other way round (day 12).
    """
    player_id, comp, season = qualified
    response = client.get(f"/players/{player_id}/xg", params={"comp": comp, "season": season})
    assert response.status_code == 200
    body = response.json()
    assert body["totals"]["shots"] == len(body["shots"]) + body["totals"]["own_goals_excluded"]
    assert body["reconciliation"]["agrees"] is True
    assert body["attacking_direction_note"]
    assert body["limitations"]
    assert body["data_attribution"] == "openplay (Noah Bair)"
    for shot in body["shots"]:
        # Every team attacks x=100 and the shot map depends on it; a shot
        # without coordinates cannot be plotted and is filtered out upstream.
        assert 0.0 <= shot["x"] <= 100.0
        assert 0.0 <= shot["y"] <= 100.0


def test_xg_endpoint_serves_a_sub_threshold_player(
    client: TestClient, sub_threshold: tuple[int, str, str]
) -> None:
    # No 422, for the same reason /report has none: these are sums over shots
    # actually taken, not per-90 rates over a sample too small to rank.
    player_id, comp, season = sub_threshold
    response = client.get(f"/players/{player_id}/xg", params={"comp": comp, "season": season})
    assert response.status_code == 200
    body = response.json()
    assert body["minutes_played"] < 900
    assert body["simulation"] is not None or body["simulation_unavailable_reason"]


def test_xg_endpoint_for_an_unknown_player_is_404(client: TestClient) -> None:
    response = client.get("/players/99999999/xg", params={"comp": "Premier League"})
    assert response.status_code == 404


def test_report_end_to_end_is_complete_without_an_llm(
    client: TestClient, qualified: tuple[int, str, str]
) -> None:
    """Day 14's report with `narrative=false`: no provider involved at all.

    Asserted as its own test because it is the property that makes the report
    a standard rather than a feature: every mandatory field is a database
    read, so the artefact exists whether or not an API key does.
    """
    player_id, comp, season = qualified
    response = client.get(
        f"/players/{player_id}/report", params={"comp": comp, "season": season, "n_similar": 3}
    )
    assert response.status_code == 200
    body = response.json()
    assert body["narrative"] is None
    assert body["qualified"] is True
    assert body["minutes_played"] >= 900
    assert body["matches"] > 0
    assert body["limitations"]
    assert body["data_attribution"] == "openplay (Noah Bair)"
    assert len(body["similarity"]["profiles"]) == 3
    assert "oyuncu kalitesi değildir" in body["similarity"]["note"]
    assert body["coverage"]["checks"] or body["coverage"]["note"]
    ranked = [
        metric
        for category in body["categories"]
        for metric in category["metrics"]
        if metric["percentile"] is not None
    ]
    assert ranked
    assert all(metric["comparison_group_size"] > 0 for metric in ranked)
    assert all(metric["definition"] and metric["formula"] for metric in ranked)


def test_report_for_a_sub_threshold_player_is_warned_not_refused(
    client: TestClient, sub_threshold: tuple[int, str, str]
) -> None:
    """Unlike `/similar`, this is a 200. See the endpoint's docstring."""
    player_id, comp, season = sub_threshold
    response = client.get(f"/players/{player_id}/report", params={"comp": comp, "season": season})
    assert response.status_code == 200
    body = response.json()
    assert body["qualified"] is False
    assert body["sample_warning"]
    assert all(
        metric["percentile"] is None
        for category in body["categories"]
        for metric in category["metrics"]
    )
    assert body["similarity"]["profiles"] == []
    assert body["similarity"]["unavailable_reason"]


def test_report_narrative_is_attached_and_audited(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, qualified: tuple[int, str, str]
) -> None:
    """The prose path, with the provider scripted to invent a number.

    The fabricated "99 gol" is the point: the endpoint must serve the report
    *and* declare the violation, because suppressing either half is how an
    unverifiable sentence reaches a reader.
    """
    from football_ai.scouting import narrative as narrative_module

    class StubNarrativeClient:
        model = "stub-narrative"

        def complete(self, messages: list[dict[str, str]]) -> str:
            return json.dumps(
                {
                    "summary": "Sezonda 99 gol attı.",
                    "role": "Test rolü.",
                    "strengths": ["Test gücü."],
                    "weaknesses": ["Test zayıflığı."],
                    "sample_comment": None,
                },
                ensure_ascii=False,
            )

    monkeypatch.setattr(narrative_module, "LiteLLMNarrativeClient", StubNarrativeClient)
    player_id, comp, season = qualified
    response = client.get(
        f"/players/{player_id}/report",
        params={"comp": comp, "season": season, "narrative": True},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["narrative"]["model"] == "stub-narrative"
    assert body["narrative_unsupported_numbers"] == ["99"]


def test_report_narrative_failure_is_502_and_does_not_hide(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, qualified: tuple[int, str, str]
) -> None:
    from football_ai.scouting import narrative as narrative_module

    class BrokenClient:
        model = "broken"

        def complete(self, messages: list[dict[str, str]]) -> str:
            return "sorry, no JSON here"

    monkeypatch.setattr(narrative_module, "LiteLLMNarrativeClient", BrokenClient)
    player_id, comp, season = qualified
    response = client.get(
        f"/players/{player_id}/report",
        params={"comp": comp, "season": season, "narrative": True},
    )
    assert response.status_code == 502


def test_report_for_an_unknown_player_is_404(client: TestClient) -> None:
    response = client.get("/players/99999999/report", params={"comp": "Premier League"})
    assert response.status_code == 404


def test_kb_ask_end_to_end_cites_every_passage(client: TestClient) -> None:
    response = client.post("/kb/ask", json={"query": "per-90 nasıl hesaplanıyor?"})
    assert response.status_code == 200
    body = response.json()
    assert body["abstained"] is False
    assert body["passages"]
    for passage in body["passages"]:
        assert passage["source"]
        assert passage["title"]
        assert passage["content"]


def test_kb_ask_dense_mode_runs_without_a_reranker(client: TestClient) -> None:
    response = client.post("/kb/ask", json={"query": "yüzdelik hesabı", "mode": "dense"})
    assert response.status_code == 200
    assert response.json()["mode"] == "dense"


def test_sql_end_to_end_executes_the_generated_query(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The guard, the read-only role and Postgres, with the model stubbed.

    The SQL below is what a correct answer looks like; what is under test is
    that the endpoint validates it, runs it as `football_ro` and serialises
    the rows.
    """
    # `comp = 'eng'`, not 'Premier League': the stored codes are what the
    # schema prompt lists, precisely because the readable name matches no rows
    # and would return an empty table instead of an error (D-024).
    sql = (
        "select player, non_penalty_goals from football.player_season "
        "where comp = 'eng' order by non_penalty_goals desc limit 3"
    )

    class StubClient:
        model = "stub"

        def complete(self, system: str, user: str) -> str:
            return f"```sql\n{sql}\n```"

    monkeypatch.setattr(generate, "LiteLLMClient", StubClient)
    monkeypatch.setattr(generate, "_schema_cache", {})
    monkeypatch.setenv("POSTGRES_USER", "")
    monkeypatch.setenv("POSTGRES_PASSWORD", "")
    response = client.post("/sql", json={"question": "en çok gol atan 3 oyuncu"})
    assert response.status_code == 200
    body = response.json()
    assert body["columns"] == ["player", "non_penalty_goals"]
    assert body["row_count"] == 3
    assert body["model"] == "stub"
    assert body["repairs_used"] == 0


def test_sql_endpoint_cannot_write(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    """Two layers, in the order they fire.

    The guard refuses this before Postgres is asked, which is why the status
    is 400 and not 403. The role is still the defence that holds - a database
    test asserts that separately in test_sql_guard_db.py - but a client must
    never see a successful write attempt here.
    """

    class WriterClient:
        model = "stub"

        def complete(self, system: str, user: str) -> str:
            return "delete from football.players"

    monkeypatch.setattr(generate, "LiteLLMClient", WriterClient)
    response = client.post("/sql", json={"question": "oyuncuları sil"})
    assert response.status_code == 400

    # And the table is still there.
    with connect(etl_dsn(), autocommit=True) as conn, conn.cursor() as cur:
        cur.execute("select count(*) from football.players")
        assert cur.fetchone()[0] > 0


def test_openapi_documents_every_endpoint(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    assert set(paths) == {
        "/health",
        "/sql",
        "/players",
        "/players/{player_id}/profile",
        "/players/{player_id}/similar",
        "/players/{player_id}/xg",
        "/players/{player_id}/report",
        "/kb/ask",
        "/agent",
        # Day 21: the operator view of what this process recorded. Behind the
        # API key like every other non-probe endpoint.
        "/ops/requests",
    }


def test_agent_end_to_end_with_the_real_tools(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, qualified: tuple[int, str, str]
) -> None:
    """The endpoint, the loop and the real tools - with the model scripted.

    What this catches that the unit tests cannot: the tool layer runs against
    the loaded database through the API's own connections and privilege
    levels, and the whole `AgentRun` has to serialise. The model is scripted
    because what it would *say* is day 16's measurement, and buying it here
    would make this test depend on a provider's uptime.
    """
    from football_ai.agents.llm import AssistantTurn, ToolCall
    from football_ai.api import app as app_module

    player_id, comp, season = qualified
    name = client.get(
        f"/players/{player_id}/profile", params={"comp": comp, "season": season}
    ).json()["player"]

    turns = [
        AssistantTurn(
            content="",
            tool_calls=(
                ToolCall(id="c1", name="player_profile", arguments={"player": str(player_id)}),
            ),
        ),
        AssistantTurn(content=f"{name} profili araç çıktısından okundu."),
    ]

    class ScriptedClient:
        model = "scripted"
        prompt_tokens = 0
        completion_tokens = 0
        dropped_parameters: ClassVar[list[str]] = []

        def complete(self, messages: list[dict], tools: list[dict]) -> AssistantTurn:
            # The tool schemas have to reach the model, otherwise the endpoint
            # has wired a decision maker with nothing to decide between.
            assert {schema["function"]["name"] for schema in tools} == {
                "sql_query",
                "player_profile",
                "similar_players",
                "xg_analysis",
                "make_chart",
                "methodology_search",
            }
            return turns.pop(0)

    monkeypatch.setattr(app_module, "LiteLLMToolClient", ScriptedClient, raising=False)
    monkeypatch.setattr(
        app_module,
        "run_agent",
        lambda question, **kwargs: _run_agent_with(question, ScriptedClient(), **kwargs),
    )

    response = client.post("/agent", json={"question": f"{name} nasıl bir oyuncu?"})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "answered"
    assert body["steps_used"] == 1
    record = body["tool_calls"][0]
    assert record["name"] == "player_profile"
    assert record["ok"] is True
    # The tool's own output, produced against the real database, is part of
    # the response: that is what makes "the LLM produced no numbers" checkable.
    payload = json.loads(record["result"])
    assert payload["player"] == name
    assert payload["minutes_played"] >= 900
    assert payload["data_attribution"] == "openplay (Noah Bair)"


def _run_agent_with(question: str, scripted: object, **kwargs: object):
    from football_ai.agents.graph import run_agent

    kwargs.pop("client", None)
    return run_agent(question, client=scripted, **kwargs)
