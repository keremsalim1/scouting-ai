"""The demo's spend cap, and the counting it depends on.

A cap that misses tokens is not a cap, so half of these tests are about what
gets counted: the agent's own calls, the calls its `sql_query` tool makes,
and the calls spent before a run fails.
"""

from __future__ import annotations

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from football_ai.agents.state import AgentRun
from football_ai.api import deps
from football_ai.api.app import create_app
from football_ai.api.budget import BudgetExceeded, LlmBudget, UnpricedModel
from football_ai.api.security import API_KEY_HEADER, SecuritySettings
from football_ai.observability import RequestLog
from football_ai.sql_agent import generate

MODEL = "gemini/gemini-3.1-flash-lite"  # $0.30 per million input tokens


def test_the_call_that_crosses_the_limit_is_recorded_and_the_next_refused() -> None:
    budget = LlmBudget(limit_usd=0.50)
    budget.check(MODEL)
    budget.record(MODEL, 2_000_000, 0)
    assert budget.spent_usd == pytest.approx(0.60)
    with pytest.raises(BudgetExceeded):
        budget.check(MODEL)


def test_spending_exactly_the_limit_closes_it() -> None:
    budget = LlmBudget(limit_usd=0.30)
    budget.record(MODEL, 1_000_000, 0)
    with pytest.raises(BudgetExceeded):
        budget.check(MODEL)


def test_an_unpriced_model_is_refused_only_when_a_limit_is_set() -> None:
    LlmBudget(limit_usd=None).check("nobody/unknown")
    with pytest.raises(UnpricedModel):
        LlmBudget(limit_usd=0.50).check(MODEL, "nobody/unknown")


@pytest.mark.parametrize("raw", ["0", "-1", "abc", "nan", "inf"])
def test_a_bad_limit_stops_startup(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    monkeypatch.setenv("LLM_BUDGET_USD", raw)
    with pytest.raises(ValueError, match="LLM_BUDGET_USD"):
        LlmBudget.from_env()


def test_no_setting_means_no_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_BUDGET_USD", "")
    budget = LlmBudget.from_env()
    budget.record(MODEL, 10**9, 0)
    budget.check(MODEL)


class _Client:
    """An LLM client that has spent nothing yet."""

    def __init__(self) -> None:
        self.model = MODEL
        self.prompt_tokens = 0
        self.completion_tokens = 0


def _app(monkeypatch: pytest.MonkeyPatch, budget: LlmBudget) -> tuple[TestClient, RequestLog]:
    log = RequestLog()
    app = create_app(security=SecuritySettings(api_key="k"), request_log=log, budget=budget)
    app.dependency_overrides[deps.readonly_conn] = lambda: None
    app.dependency_overrides[deps.models] = lambda: SimpleNamespace(rag_config=None)
    monkeypatch.setattr("football_ai.api.app.generate.LiteLLMClient", _Client)
    monkeypatch.setattr("football_ai.api.app.LiteLLMToolClient", _Client)
    monkeypatch.setattr("football_ai.api.app.narrative_module.LiteLLMNarrativeClient", _Client)
    return TestClient(app, headers={API_KEY_HEADER: "k"}), log


@pytest.fixture
def spent(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    budget = LlmBudget(limit_usd=0.10)
    budget.record(MODEL, 1_000_000, 0)

    def never(*args: object, **kwargs: object) -> None:
        pytest.fail("work was started although the budget is spent")

    monkeypatch.setattr("football_ai.api.app.generate.run", never)
    monkeypatch.setattr("football_ai.api.app.run_agent", never)
    monkeypatch.setattr("football_ai.api.app.write_narrative", never)
    client, _ = _app(monkeypatch, budget)
    with client:
        yield client


def test_exhausted_budget_is_402_on_every_llm_path(
    spent: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "football_ai.api.app.scouting_report",
        lambda *a, **k: pytest.fail("the report was built before the budget was checked"),
    )
    responses = [
        spent.post("/sql", json={"question": "en çok gol atan kim"}),
        spent.post("/agent", json={"question": "en çok gol atan kim"}),
        spent.get("/players/1/report", params={"comp": "eng", "narrative": True}),
    ]
    assert [response.status_code for response in responses] == [402, 402, 402]
    assert "budget" in responses[0].json()["detail"]


def test_exhausted_budget_leaves_profiles_working(
    spent: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from test_api import _profile

    monkeypatch.setattr("football_ai.api.app.player_profile", lambda *a, **k: _profile())
    assert spent.get("/players/1/profile", params={"comp": "eng"}).status_code == 200


def _spend(kwargs: dict) -> None:
    kwargs["client"].prompt_tokens += 100
    kwargs["ctx"].sql_client.prompt_tokens += 200


def test_agent_counts_its_sql_tool(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(question: str, **kwargs: object) -> AgentRun:
        _spend(kwargs)
        return AgentRun(
            question=question,
            status="answered",
            answer="Cevap.",
            tool_calls=[],
            steps_used=1,
            max_steps=6,
            model=MODEL,
            elapsed_s=0.1,
            prompt_tokens=100,
        )

    monkeypatch.setattr("football_ai.api.app.run_agent", fake)
    budget = LlmBudget()
    client, log = _app(monkeypatch, budget)
    with client:
        assert client.post("/agent", json={"question": "soru nedir"}).status_code == 200
    assert log.records()[0].prompt_tokens == 300
    assert budget.spent_usd == pytest.approx(300 * 0.30 / 1_000_000)


def test_agent_counts_tokens_when_the_quota_runs_out(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake(question: str, **kwargs: object) -> None:
        _spend(kwargs)
        raise generate.QuotaExhausted("daily quota is gone")

    monkeypatch.setattr("football_ai.api.app.run_agent", fake)
    client, log = _app(monkeypatch, LlmBudget())
    with client:
        assert client.post("/agent", json={"question": "soru nedir"}).status_code == 429
    assert log.records()[0].prompt_tokens == 300
