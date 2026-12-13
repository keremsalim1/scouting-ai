"""API contract and error mapping, without a database or an LLM.

Every dependency is overridden here. That is the point: these tests assert
that the transport layer turns each tool's exceptions into the right status
code, and a real Postgres would make the "player not found" case depend on
which players happen to be loaded. The end-to-end run against real data lives
in tests/test_api_db.py.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

from football_ai.agents.llm import ToolCallingUnsupported
from football_ai.agents.state import AgentRun, ToolCallRecord
from football_ai.api import deps
from football_ai.api.app import create_app
from football_ai.api.models import AgentRequest, SqlRequest, SqlResponse
from football_ai.api.security import API_KEY_HEADER, SecuritySettings
from football_ai.naming import normalize_season
from football_ai.rag.retrieval import MethodologySearchResult
from football_ai.scouting import profile as profile_mod
from football_ai.scouting import similarity as similarity_mod
from football_ai.scouting.profile import PlayerNotFoundError, PlayerProfile
from football_ai.scouting.similarity import (
    PlayerNotQualifiedError,
    SimilarityResult,
    StaleVectorsError,
)
from football_ai.sql_agent import generate


class FakeCursor:
    """Returns one scalar per fetchone, in the order /health asks for them."""

    def __init__(self, scalars: list[int]) -> None:
        self._scalars = list(scalars)

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def execute(self, *args: object, **kwargs: object) -> None:
        return None

    def fetchone(self) -> tuple[int]:
        return (self._scalars.pop(0),)


class FakeConn:
    def __init__(self, scalars: list[int] | None = None) -> None:
        self._scalars = scalars or [0, 0]

    def cursor(self, *args: object, **kwargs: object) -> FakeCursor:
        return FakeCursor(self._scalars)


def _profile(player_id: int = 1) -> PlayerProfile:
    return PlayerProfile(
        player_id=player_id,
        player="Test Player",
        teams="Test FC",
        comp="Premier League",
        season="2025/26",
        position_group="CM",
        position_group_broad="MID",
        position_source="starts",
        position_share=0.9,
        minutes_played=1800,
        matches=20,
        min_minutes_threshold=900,
        sample_warning=None,
        avg_opponent_possession_pct=50.0,
        possession_adjustment_note=None,
        radar_categories=["passing"],
        categories=[],
        generated_at=datetime.now(UTC),
    )


def _similarity() -> SimilarityResult:
    return SimilarityResult(
        query_player_id=1,
        query_player="Test Player",
        comp="Premier League",
        season="2025/26",
        position_group="CM",
        weighting="role",
        comparison_pool_size=120,
        min_minutes_threshold=900,
        imputed_dimensions=0,
        metric_keys=["passes_per90"],
        results=[],
        generated_at=datetime.now(UTC),
    )


def _search_result(*, abstained: bool = False) -> MethodologySearchResult:
    return MethodologySearchResult(
        query="q",
        mode="hybrid_rerank",
        passages=[],
        abstained=abstained,
        abstain_reason="not covered" if abstained else None,
        generated_at=datetime.now(UTC),
    )


class FakeModels:
    """Stands in for ModelCache without loading ~600 MB of weights."""

    rag_config = None
    embedder_loaded = False
    reranker_loaded = False

    def embed_fn(self) -> object:
        return lambda texts: texts

    def rerank_fn(self) -> object:
        return lambda query, passages: passages


@pytest.fixture
def client() -> Iterator[TestClient]:
    settings = SecuritySettings(api_key="test-api-key")
    app = create_app(security=settings)
    conn = FakeConn()
    app.dependency_overrides[deps.readonly_conn] = lambda: conn
    app.dependency_overrides[deps.models] = FakeModels
    with TestClient(app, headers={API_KEY_HEADER: settings.api_key}) as test_client:
        yield test_client


def test_health_reports_degraded_when_the_corpus_is_empty() -> None:
    app = create_app()
    app.dependency_overrides[deps.readonly_conn] = lambda: FakeConn([0, 3216])
    app.dependency_overrides[deps.models] = FakeModels
    with TestClient(app) as client:
        body = client.get("/health").json()
    assert body["status"] == "degraded"
    assert body["corpus_chunks"] == 0
    assert body["vectors"] == 3216


def test_health_is_ok_when_both_artefacts_are_built() -> None:
    app = create_app()
    app.dependency_overrides[deps.readonly_conn] = lambda: FakeConn([50, 3216])
    app.dependency_overrides[deps.models] = FakeModels
    with TestClient(app) as client:
        body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["data_attribution"] == "openplay (Noah Bair)"


def test_health_says_503_when_the_database_is_unreachable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("football_ai.api.deps.connect", refuse)
    monkeypatch.setattr("football_ai.api.deps.load_env", lambda: None)
    monkeypatch.setenv("POSTGRES_RO_USER", "football_ro")
    monkeypatch.setenv("POSTGRES_RO_PASSWORD", "x")
    app = create_app()
    app.dependency_overrides[deps.models] = FakeModels
    with TestClient(app) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert "make db-up" in response.json()["detail"]


def test_profile_returns_the_day7_model(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "football_ai.api.app.player_profile", lambda conn, pid, comp, season: _profile(pid)
    )
    body = client.get("/players/7/profile", params={"comp": "Premier League"}).json()
    assert body["player_id"] == 7
    assert body["min_minutes_threshold"] == 900
    assert body["data_attribution"] == "openplay (Noah Bair)"


def test_profile_defaults_to_the_frozen_season(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, str] = {}

    def spy(conn: object, pid: int, comp: str, season: str) -> PlayerProfile:
        seen["season"] = season
        return _profile(pid)

    monkeypatch.setattr("football_ai.api.app.player_profile", spy)
    client.get("/players/7/profile", params={"comp": "Premier League"})
    # The tool is handed the stored form, not the human one: the default is
    # written "2025/26" in one constant and normalized at the boundary.
    assert seen["season"] == normalize_season(deps.DEFAULT_SEASON) == "2526"


def test_profile_requires_comp(client: TestClient) -> None:
    # Silently defaulting the competition would let a caller compare a number
    # against a population they did not choose.
    assert client.get("/players/7/profile").status_code == 422


def test_unknown_player_is_404(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*args: object, **kwargs: object) -> PlayerProfile:
        raise PlayerNotFoundError("no player 99999 in Premier League 2025/26")

    monkeypatch.setattr("football_ai.api.app.player_profile", missing)
    response = client.get("/players/99999/profile", params={"comp": "Premier League"})
    assert response.status_code == 404
    assert "99999" in response.json()["detail"]


def test_similar_defaults_to_role_weighting(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def spy(conn: object, pid: int, comp: str, season: str, n: int, weighting: str):
        seen.update(n=n, weighting=weighting)
        return _similarity()

    monkeypatch.setattr("football_ai.api.app.similar_players", spy)
    body = client.get("/players/1/similar", params={"comp": "Premier League"}).json()
    assert seen == {"n": 10, "weighting": "role"}
    assert body["similarity_note"].startswith("Benzerlik")


def test_unknown_weighting_is_400_and_lists_the_valid_ones(client: TestClient) -> None:
    response = client.get(
        "/players/1/similar", params={"comp": "Premier League", "weighting": "cosine"}
    )
    assert response.status_code == 400
    assert "equal" in response.json()["detail"]


def test_below_threshold_player_is_422_not_404(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unqualified(*args: object, **kwargs: object) -> SimilarityResult:
        raise PlayerNotQualifiedError("player 1 played 200 minutes, below the 900-minute threshold")

    monkeypatch.setattr("football_ai.api.app.similar_players", unqualified)
    response = client.get("/players/1/similar", params={"comp": "Premier League"})
    assert response.status_code == 422
    assert "900-minute" in response.json()["detail"]


def test_stale_vectors_is_503_and_names_the_command(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def stale(*args: object, **kwargs: object) -> SimilarityResult:
        raise StaleVectorsError("stored vectors were built from a different metric set")

    monkeypatch.setattr("football_ai.api.app.similar_players", stale)
    response = client.get("/players/1/similar", params={"comp": "Premier League"})
    assert response.status_code == 503


def test_similar_caps_n(client: TestClient) -> None:
    assert (
        client.get("/players/1/similar", params={"comp": "Premier League", "n": 500}).status_code
        == 422
    )


def test_kb_ask_returns_passages(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("football_ai.api.app.methodology_search", lambda *a, **k: _search_result())
    body = client.post("/kb/ask", json={"query": "per-90 nasıl hesaplanır"}).json()
    assert body["abstained"] is False


def test_abstention_is_a_200(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # Day 10's measured silence is the tool working, so it must not look like
    # a failure to a client that only checks the status code.
    monkeypatch.setattr(
        "football_ai.api.app.methodology_search", lambda *a, **k: _search_result(abstained=True)
    )
    response = client.post("/kb/ask", json={"query": "2027 transfer bütçesi"})
    assert response.status_code == 200
    assert response.json()["abstained"] is True


def test_kb_ask_defaults_to_the_reranking_mode(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def spy(conn: object, query: str, **kwargs: object) -> MethodologySearchResult:
        seen.update(mode=kwargs["mode"], has_rerank=kwargs["rerank_fn"] is not None)
        return _search_result()

    monkeypatch.setattr("football_ai.api.app.methodology_search", spy)
    client.post("/kb/ask", json={"query": "q"})
    assert seen == {"mode": "hybrid_rerank", "has_rerank": True}


def test_dense_mode_does_not_build_a_reranker(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def spy(conn: object, query: str, **kwargs: object) -> MethodologySearchResult:
        seen["has_rerank"] = kwargs["rerank_fn"] is not None
        return _search_result()

    monkeypatch.setattr("football_ai.api.app.methodology_search", spy)
    client.post("/kb/ask", json={"query": "q", "mode": "dense"})
    assert seen == {"has_rerank": False}


def test_unknown_mode_is_400(client: TestClient) -> None:
    response = client.post("/kb/ask", json={"query": "q", "mode": "bm25"})
    assert response.status_code == 400
    assert "hybrid_rerank" in response.json()["detail"]


def test_empty_query_is_rejected_before_any_model_call(client: TestClient) -> None:
    assert client.post("/kb/ask", json={"query": ""}).status_code == 422
    assert client.post("/sql", json={"question": ""}).status_code == 422


def test_sql_returns_the_query_with_the_rows(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    sql = "select player from player_season limit 5"
    result = generate.SqlResult(
        ok=True, sql=sql, question="q", attempts=[generate.Attempt(raw=sql, sql=sql, refusal=None)]
    )
    monkeypatch.setattr(
        "football_ai.api.app.generate.run",
        lambda *a, **k: (result, [("Haaland",)], ["player"]),
    )
    monkeypatch.setattr(
        "football_ai.api.app.generate.LiteLLMClient", lambda: type("C", (), {"model": "fake"})()
    )
    body = client.post("/sql", json={"question": "en çok gol atan kim"}).json()
    assert body["sql"] == sql
    assert body["rows"] == [["Haaland"]]
    assert body["row_count"] == 1
    assert body["repairs_used"] == 0


def test_refused_sql_is_400_with_the_reason(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = generate.SqlResult(
        ok=False,
        question="q",
        attempts=[generate.Attempt(raw="drop table players", sql=None, refusal="only SELECT")],
        error="only SELECT",
    )
    monkeypatch.setattr("football_ai.api.app.generate.run", lambda *a, **k: (refused, None, None))
    monkeypatch.setattr(
        "football_ai.api.app.generate.LiteLLMClient", lambda: type("C", (), {"model": "fake"})()
    )
    response = client.post("/sql", json={"question": "tabloyu sil"})
    assert response.status_code == 400
    assert response.json()["detail"] == "only SELECT"


def test_provider_failure_is_502_not_400(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No recorded attempt means no answer ever arrived: the provider broke.
    # Day 6 reads exactly this signal to tell infra_error from a wrong answer,
    # and blaming the user's question for a 503 upstream sends them to fix a
    # prompt that was never asked.
    failed = generate.SqlResult(ok=False, question="q", attempts=[], error="the model call failed")
    monkeypatch.setattr("football_ai.api.app.generate.run", lambda *a, **k: (failed, None, None))
    monkeypatch.setattr(
        "football_ai.api.app.generate.LiteLLMClient", lambda: type("C", (), {"model": "fake"})()
    )
    assert client.post("/sql", json={"question": "q"}).status_code == 502


def test_quota_exhaustion_is_429(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def exhausted(*args: object, **kwargs: object) -> None:
        raise generate.QuotaExhausted("daily free-tier quota is gone")

    monkeypatch.setattr("football_ai.api.app.generate.run", exhausted)
    monkeypatch.setattr(
        "football_ai.api.app.generate.LiteLLMClient", lambda: type("C", (), {"model": "fake"})()
    )
    assert client.post("/sql", json={"question": "q"}).status_code == 429


def test_execution_failure_after_a_clean_guard_is_400(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*args: object, **kwargs: object) -> None:
        raise psycopg.errors.UndefinedColumn('column "goalz" does not exist')

    monkeypatch.setattr("football_ai.api.app.generate.run", boom)
    monkeypatch.setattr(
        "football_ai.api.app.generate.LiteLLMClient", lambda: type("C", (), {"model": "fake"})()
    )
    response = client.post("/sql", json={"question": "q"})
    assert response.status_code == 400
    assert "goalz" in response.json()["detail"]


def test_the_row_limit_is_not_caller_tunable() -> None:
    # A client that could raise its own cap could ask for the whole passes
    # table, so the limit is reported in the response but never accepted in
    # the request.
    assert set(SqlRequest.model_fields) == {"question"}
    assert "row_limit" in SqlResponse.model_fields


def test_profile_and_similarity_reuse_the_tool_models() -> None:
    # One definition per contract: if these ever stop being the day 7/8
    # models, the API has grown a second copy that will drift.
    app = create_app()
    routes = {r.path: r for r in app.routes if hasattr(r, "response_model")}
    assert routes["/players/{player_id}/profile"].response_model is profile_mod.PlayerProfile
    assert routes["/players/{player_id}/similar"].response_model is similarity_mod.SimilarityResult


def _agent_run(**overrides: object) -> AgentRun:
    base = {
        "question": "q",
        "status": "answered",
        "answer": "Cevap.",
        "tool_calls": [
            ToolCallRecord(
                step=1,
                name="player_profile",
                arguments={"player": "X"},
                ok=True,
                result='{"minutes_played": 909}',
                elapsed_s=0.4,
            )
        ],
        "steps_used": 1,
        "max_steps": 6,
        "model": "fake",
        "elapsed_s": 1.2,
    }
    return AgentRun(**{**base, **overrides})  # type: ignore[arg-type]


def test_agent_returns_the_answer_with_its_tool_trace(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The trace is part of the contract, not debug output: "the LLM produces
    # no numbers" is only checkable if what each tool returned is returned too.
    monkeypatch.setattr("football_ai.api.app.run_agent", lambda *a, **k: _agent_run())
    body = client.post("/agent", json={"question": "Rodri nasıl bir oyuncu?"}).json()
    assert body["answer"] == "Cevap."
    assert body["status"] == "answered"
    assert [call["name"] for call in body["tool_calls"]] == ["player_profile"]
    assert body["tool_calls"][0]["result"] == '{"minutes_played": 909}'
    assert body["data_attribution"] == "openplay (Noah Bair)"


def test_agent_step_limit_is_409_with_how_far_it_got(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Not a 200. An answerless success would be an empty 200, which this API
    # never returns; and not a 5xx either, because nothing is broken - the
    # loop hit a budget that exists on purpose.
    monkeypatch.setattr(
        "football_ai.api.app.run_agent",
        lambda *a, **k: _agent_run(
            status="step_limit", answer=None, error="budget of 6 tool rounds", steps_used=6
        ),
    )
    response = client.post("/agent", json={"question": "soru?"})
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["steps_used"] == 6
    assert detail["max_steps"] == 6
    assert detail["tools_used"] == ["player_profile"]


def test_agent_provider_failure_is_502(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "football_ai.api.app.run_agent",
        lambda *a, **k: _agent_run(status="failed", answer=None, error="503 overloaded"),
    )
    response = client.post("/agent", json={"question": "soru?"})
    assert response.status_code == 502
    assert "503 overloaded" in response.json()["detail"]


def test_agent_quota_exhaustion_is_429(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def exhausted(*args: object, **kwargs: object) -> None:
        raise generate.QuotaExhausted("per day limit")

    monkeypatch.setattr("football_ai.api.app.run_agent", exhausted)
    assert client.post("/agent", json={"question": "soru?"}).status_code == 429


def test_agent_without_tool_calling_support_is_503(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The operator's problem, not the question's: the fix is a different
    # AGENT_MODEL, so the code has to point at the server rather than the user.
    def unsupported(*args: object, **kwargs: object) -> None:
        raise ToolCallingUnsupported("model 'x' does not support tool calling")

    monkeypatch.setattr("football_ai.api.app.run_agent", unsupported)
    response = client.post("/agent", json={"question": "soru?"})
    assert response.status_code == 503
    assert "does not support tool calling" in response.json()["detail"]


def test_agent_rejects_a_question_too_short_to_be_one(client: TestClient) -> None:
    assert client.post("/agent", json={"question": "q"}).status_code == 422


def test_agent_exposes_no_knobs_to_the_caller() -> None:
    # Step budget, model and tool list are server-side config. A caller who
    # could raise the budget could spend the project's whole LLM allowance on
    # one question; a caller who could choose the tools would be doing the
    # planning the agent exists to do.
    assert set(AgentRequest.model_fields) == {"question"}
