"""The run/grade split, the cache, and the report's arithmetic.

No model and no database: `run_suite` is given a scripted client through the
graph's own seam, which is the same thing day 13's graph tests do.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import ClassVar

import pytest

from football_ai.agents.config import AgentConfig
from football_ai.agents.graph import MODEL_CALL_FAILED
from football_ai.agents.state import AgentRun, ToolCallRecord
from football_ai.evals.agent import runner
from football_ai.evals.agent.goldset import GoldSet, Success, Task, Thresholds
from football_ai.evals.agent.judge import score
from football_ai.evals.agent.report import gate, resources, scores, to_markdown
from football_ai.evals.agent.runner import RunStore, SuiteResult, facts_for, run_suite
from football_ai.evals.agent.tracking import metrics_for, params_for
from football_ai.pricing import cost_usd


def _config() -> AgentConfig:
    return AgentConfig(
        version=1,
        max_steps=6,
        max_calls_per_step=4,
        similar_default_n=10,
        similar_weighting="role",
        methodology_mode="hybrid_rerank",
        max_sql_rows=20,
        max_tool_chars=12000,
    )


def _run(question: str = "Soru?", **overrides: object) -> AgentRun:
    base: dict = {
        "question": question,
        "status": "answered",
        "answer": "Cevap: 27.",
        "tool_calls": [
            ToolCallRecord(
                step=1,
                name="sql_query",
                arguments={},
                ok=True,
                result='{"goals": 27}',
                elapsed_s=0.2,
            )
        ],
        "steps_used": 2,
        "max_steps": 6,
        "model": "fake/model",
        "elapsed_s": 12.5,
        "prompt_tokens": 1000,
        "completion_tokens": 100,
        "generated_at": datetime.now(UTC),
    }
    return AgentRun(**{**base, **overrides})  # type: ignore[arg-type]


def _task(task_id: str = "t-01", **overrides: object) -> Task:
    base: dict = {
        "id": task_id,
        "category": "sql",
        "question": "Soru?",
        "why": "w",
        "expect_tools": ("sql_query",),
        "allow_tools": (),
        "forbid_tools": (),
        "expect_status": "answered",
        "success": Success(contains=("Cevap",)),
    }
    return Task(**{**base, **overrides})  # type: ignore[arg-type]


def _gold(*tasks: Task) -> GoldSet:
    return GoldSet(
        tasks=tasks,
        thresholds=Thresholds(tool_choice=0.85, task_success=0.70),
        path=Path("evals/agent/tasks.yaml"),
    )


class _FakeClient:
    """Stands in for `LiteLLMToolClient`; counts how often it was asked."""

    def __init__(self) -> None:
        self.model = "fake/model"
        self.retries_used = 0
        self.dropped_parameters: list[str] = []


def _suite(*scored: tuple[Task, AgentRun], **overrides: object) -> SuiteResult:
    base = SuiteResult(
        model="fake/model",
        scores=[score(task, run, {}) for task, run in scored],
        thresholds_tool_choice=0.85,
        thresholds_task_success=0.70,
        total_tasks=len(scored),
    )
    for key, value in overrides.items():
        setattr(base, key, value)
    return base


# ------------------------------------------------------------------- store


def test_a_run_survives_a_round_trip_through_the_store(tmp_path: Path) -> None:
    store = RunStore(root=tmp_path, model="gemini/gemini-3.8-flash")
    store.save("t-01", _run())
    loaded = store.load("t-01")
    assert loaded is not None
    assert loaded.answer == "Cevap: 27."
    assert loaded.tool_calls[0].result == '{"goals": 27}'


def test_the_store_separates_models(tmp_path: Path) -> None:
    # Two models' runs under one name would mix two measurements.
    RunStore(root=tmp_path, model="a/one").save("t-01", _run())
    assert RunStore(root=tmp_path, model="b/two").load("t-01") is None


def test_a_slash_in_the_model_name_does_not_become_a_directory(tmp_path: Path) -> None:
    store = RunStore(root=tmp_path, model="gemini/gemini-3.8-flash")
    store.save("t-01", _run())
    assert store.directory.parent == tmp_path


# ------------------------------------------------------------------ runner


def test_a_cached_run_is_scored_without_calling_the_model(tmp_path: Path) -> None:
    task = _task()
    store = RunStore(root=tmp_path, model="fake/model")
    store.save(task.id, _run())
    suite = run_suite(
        _gold(task),
        [task],
        client=_FakeClient(),  # type: ignore[arg-type]
        config=_config(),
        context_factory=lambda _config: pytest.fail("the context was built for a cached run"),
        facts={},
        store=store,
    )
    assert suite.cached == 1
    assert suite.executed == 0
    assert suite.scores[0].passed


def test_regrade_skips_a_task_with_no_cached_run_rather_than_paying_for_it(
    tmp_path: Path,
) -> None:
    task = _task()
    suite = run_suite(
        _gold(task),
        [task],
        client=_FakeClient(),  # type: ignore[arg-type]
        config=_config(),
        context_factory=lambda _config: pytest.fail("regrade must not build a context"),
        facts={},
        store=RunStore(root=tmp_path, model="fake/model"),
        regrade_only=True,
    )
    assert suite.scores == []
    assert suite.executed == 0


def test_facts_are_grouped_by_task_from_the_validations_flat_map() -> None:
    class _Validation:
        resolved: ClassVar[dict] = {
            "sql-01.goals": {"label": "goals", "value": 27},
            "sql-01.player": {"label": "player", "value": "Haaland"},
            "sql-02.team": {"label": "team", "value": "Inter"},
        }

    grouped = facts_for(_Validation())  # type: ignore[arg-type]
    assert grouped == {
        "sql-01": {"goals": 27, "player": "Haaland"},
        "sql-02": {"team": "Inter"},
    }


# ------------------------------------------------------------------ report


def test_a_rate_is_never_printed_without_its_denominator() -> None:
    suite = _suite((_task("a"), _run()), (_task("b"), _run(answer="")))
    measured = scores(suite)
    assert str(measured.task_success) == "50.0% (1/2)"


def test_latency_comes_from_each_run_not_from_the_suites_wall_clock() -> None:
    # A re-graded suite reads cached runs in milliseconds; reporting that as
    # the agent's latency would get faster every time the judge is fixed.
    suite = _suite((_task("a"), _run(elapsed_s=10.0)), (_task("b"), _run(elapsed_s=30.0)))
    suite.wall_clock_s = 0.01
    used = resources(suite)
    assert used.median_s == 20.0
    assert used.max_s == 30.0


def test_cost_uses_the_shared_price_table() -> None:
    suite = _suite((_task("a"), _run(model="gemini/gemini-3.8-flash")))
    suite.model = "gemini/gemini-3.8-flash"
    used = resources(suite)
    # Compared with the table, not a literal: flash prices change on 2027-01-01.
    assert used.cost == pytest.approx(cost_usd("gemini/gemini-3.8-flash", 1000, 100))


def test_an_unpriced_model_reports_tokens_and_no_cost() -> None:
    assert resources(_suite((_task("a"), _run()))).cost is None


def test_the_gate_reads_both_bars_and_names_the_one_that_failed() -> None:
    passing = _suite(*[(_task(f"t{i}"), _run()) for i in range(10)])
    assert gate(passing) == (True, [])

    failing = _suite(*[(_task(f"t{i}"), _run(answer="")) for i in range(10)])
    ok, reasons = gate(failing)
    assert not ok
    assert any("görev başarısı" in reason for reason in reasons)


def test_an_incomplete_run_cannot_clear_the_gate() -> None:
    # Ten perfect tasks out of thirty is not 100%; it is an unmeasured
    # criterion, and a green gate would say otherwise.
    suite = _suite(*[(_task(f"t{i}"), _run()) for i in range(10)], total_tasks=30)
    ok, reasons = gate(suite)
    assert not ok
    assert any("puanlandı" in reason for reason in reasons)


def test_grounding_is_in_the_report_but_not_in_the_gate() -> None:
    suite = _suite(*[(_task(f"t{i}"), _run(answer="Cevap: 31.")) for i in range(5)])
    assert scores(suite).grounded.hits == 0
    assert gate(suite)[0] is True
    markdown = to_markdown(suite, _gold(_task()), tracing="off")
    assert "grounding" in markdown
    assert "dayanaksız sayı: 31" in markdown


def test_the_markdown_carries_the_thresholds_and_the_attribution() -> None:
    markdown = to_markdown(_suite((_task("a"), _run())), _gold(_task("a")), tracing="off")
    assert "85%" in markdown
    assert "70%" in markdown
    assert "openplay (Noah Bair)" in markdown


# ---------------------------------------------------------------- tracking


def test_mlflow_parameters_carry_the_agent_config_beside_the_metrics() -> None:
    suite = _suite((_task("a"), _run()))
    params = params_for(suite, _config())
    assert params["max_steps"] == 6
    assert params["threshold_tool_choice"] == 0.85
    metrics = metrics_for(suite)
    assert metrics["tool_choice"] == 1.0
    assert metrics["prompt_tokens"] == 1000.0


def test_a_task_the_model_never_answered_is_neither_scored_nor_cached(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A dropped connection once printed "0/30" as if the agent had failed."""
    offline = _run(
        status="failed", answer=None, tool_calls=[], error=f"{MODEL_CALL_FAILED}: getaddrinfo"
    )
    answers = iter([_run(), offline])
    monkeypatch.setattr(runner, "run_agent", lambda *_args, **_kwargs: next(answers))
    reached, lost = _task("t-01"), _task("t-02")
    store = RunStore(root=tmp_path, model="fake")
    suite = run_suite(
        _gold(reached, lost),
        [reached, lost],
        client=_FakeClient(),  # type: ignore[arg-type]
        config=_config(),
        context_factory=lambda _config: None,  # type: ignore[arg-type,return-value]
        facts={},
        store=store,
    )
    assert [s.task.id for s in suite.scores] == ["t-01"]
    assert suite.infra_errors == ["t-02"]
    assert store.load("t-02") is None
    passed, reasons = gate(suite)
    assert not passed
    assert any("t-02" in reason for reason in reasons)
