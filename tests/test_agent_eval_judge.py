"""The judge, exercised on hand-built runs.

Day 6's lesson one layer up: the thing that turned 66.7% into 80.6% was a
judge bug, not a prompt. A judge nothing tests is a judge whose bugs get
attributed to the agent.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from decimal import Decimal

from football_ai.agents.state import AgentRun, ToolCallRecord
from football_ai.evals.agent.goldset import ExpectedFact, Success, Task
from football_ai.evals.agent.judge import allowed_numbers, score, unsupported_numbers


def _run(**overrides: object) -> AgentRun:
    base: dict = {
        "question": "Soru?",
        "status": "answered",
        "answer": "Cevap.",
        "tool_calls": [],
        "steps_used": 1,
        "max_steps": 6,
        "model": "fake",
        "elapsed_s": 1.0,
        "generated_at": datetime.now(UTC),
    }
    return AgentRun(**{**base, **overrides})  # type: ignore[arg-type]


def _call(name: str, payload: object = None, *, ok: bool = True) -> ToolCallRecord:
    return ToolCallRecord(
        step=1,
        name=name,
        arguments={},
        ok=ok,
        result=json.dumps(payload if payload is not None else {}),
        elapsed_s=0.1,
    )


def _task(**overrides: object) -> Task:
    base: dict = {
        "id": "t-01",
        "category": "sql",
        "question": "Soru?",
        "why": "w",
        "expect_tools": ("sql_query",),
        "allow_tools": (),
        "forbid_tools": (),
        "expect_status": "answered",
        "success": Success(),
    }
    return Task(**{**base, **overrides})  # type: ignore[arg-type]


# ------------------------------------------------------------- tool choice


def test_tool_choice_and_task_success_are_independent() -> None:
    # The right answer reached through the wrong tool: one dimension fails and
    # the other passes. Collapsing them would hide an accident.
    task = _task(
        expect_tools=("player_profile",),
        success=Success(contains=("Rodri",)),
    )
    result = score(task, _run(answer="Rodri iyi oynadı.", tool_calls=[_call("sql_query")]), {})
    assert result.tool_choice is False
    assert result.task_success is True
    assert result.passed is False


def test_a_forbidden_tool_fails_tool_choice_even_when_the_expected_one_ran() -> None:
    task = _task(expect_tools=("sql_query",), forbid_tools=("similar_players",))
    result = score(
        task,
        _run(tool_calls=[_call("sql_query"), _call("similar_players")]),
        {},
    )
    assert result.tool_choice is False
    assert "called forbidden" in result.tool_failures[0]


def test_an_unlisted_tool_is_recorded_but_not_penalised() -> None:
    task = _task(expect_tools=("sql_query",))
    result = score(task, _run(tool_calls=[_call("sql_query"), _call("player_profile")]), {})
    assert result.tool_choice is True
    assert result.extra_tools == ["player_profile"]


# ------------------------------------------------------------ task success


def test_a_fact_is_matched_with_rounding_tolerance_and_both_separators() -> None:
    task = _task(success=Success(expect=(ExpectedFact("pass_pct", "select 1"),)))
    facts = {"pass_pct": 89.85863552550707}
    assert score(task, _run(answer="Pas isabeti %89,9."), facts).task_success
    assert score(task, _run(answer="Pass pct 89.86"), facts).task_success
    assert not score(task, _run(answer="Pas isabeti %91."), facts).task_success


def test_a_decimal_from_postgres_is_a_number_not_a_string() -> None:
    # The `json.dumps(default=str)` trap from day 13, in judge form: a
    # Decimal compared as text would need the answer to write "27" exactly.
    task = _task(success=Success(expect=(ExpectedFact("goals", "select 1"),)))
    assert score(task, _run(answer="27 gol attı."), {"goals": Decimal("27")}).task_success


def test_a_name_matches_without_its_diacritics() -> None:
    task = _task(success=Success(expect=(ExpectedFact("player", "select 1"),)))
    assert score(
        task, _run(answer="En benzer oyuncu Marc Casado."), {"player": "Marc Casadó"}
    ).task_success


def test_a_missing_reference_value_is_reported_as_a_gold_set_error() -> None:
    task = _task(success=Success(expect=(ExpectedFact("goals", "select 1"),)))
    result = score(task, _run(answer="27 gol."), {})
    assert not result.task_success
    assert "gold set error" in result.success_failures[0]


def test_contains_any_needs_one_hit_per_group() -> None:
    task = _task(success=Success(contains_any=(("dakika",), ("eşik", "altında"))))
    assert score(task, _run(answer="40 dakika, eşiğin altında."), {}).task_success
    assert not score(task, _run(answer="40 dakika oynadı."), {}).task_success


def test_the_wrong_status_fails_success_whatever_the_prose_says() -> None:
    task = _task(success=Success(contains=("Cevap",)))
    result = score(task, _run(status="step_limit", answer="Cevap."), {})
    assert not result.task_success


def test_cite_is_structural_not_a_word_search() -> None:
    # A fluent "there is no record of that" written on top of an abstention
    # passed day 13's first keyword check. This is what replaced it.
    task = _task(
        expect_tools=("methodology_search",),
        success=Success(cite=True),
    )
    abstained = _call("methodology_search", {"abstained": True, "passages": []})
    cited = _call("methodology_search", {"abstained": False, "passages": [{"source": "kb/x.md"}]})
    assert not score(task, _run(answer="Kayıt yok.", tool_calls=[abstained]), {}).task_success
    assert score(task, _run(answer="Kayıt yok.", tool_calls=[cited]), {}).task_success


# -------------------------------------------------------------- grounding


def test_a_number_in_a_tool_result_is_grounded() -> None:
    run = _run(answer="27 gol attı.", tool_calls=[_call("sql_query", {"goals": 27})])
    assert unsupported_numbers(run) == []


def test_a_number_nowhere_in_the_evidence_is_flagged() -> None:
    run = _run(answer="31 gol attı.", tool_calls=[_call("sql_query", {"goals": 27})])
    assert unsupported_numbers(run) == ["31"]


def test_a_probability_quoted_as_a_percentage_is_grounded() -> None:
    run = _run(
        answer="Bu sonucun olasılığı %83,0.",
        tool_calls=[_call("xg_analysis", {"prob_at_least_actual": 0.83})],
    )
    assert unsupported_numbers(run) == []


def test_the_users_own_number_is_not_a_fabrication() -> None:
    run = _run(question="En benzeyen 5 oyuncu?", answer="İşte 5 oyuncu.")
    assert unsupported_numbers(run) == []


def test_list_positions_come_from_the_longest_list_in_the_evidence() -> None:
    run = _run(
        answer="1. Pedri 2. Casado 3. Cairney",
        tool_calls=[_call("similar_players", {"results": [{"a": 1}, {"a": 1}, {"a": 1}]})],
    )
    assert unsupported_numbers(run) == []
    run_without = _run(answer="3. sırada.", tool_calls=[_call("sql_query", {"x": 9})])
    assert unsupported_numbers(run_without) == ["3"]


def test_naming_an_out_of_scope_season_is_not_a_fabrication() -> None:
    # The refusal task's correct answer is "my data covers 2025/26, not
    # 2026/27". The tokenizer splits a label into halves, so "27" was flagged
    # on the one task where naming the season is the right answer.
    run = _run(
        question="Gelecek sezon kaç gol atar?",
        answer="Verim 2025/26 ile sınırlı; 2026/27 için tahmin yapamam.",
    )
    assert unsupported_numbers(run) == []


def test_a_bare_number_is_still_flagged_when_no_label_carries_it() -> None:
    run = _run(answer="Gelecek sezon 27 gol atar.")
    assert unsupported_numbers(run) == ["27"]


def test_the_season_halves_are_evidence() -> None:
    assert {2025.0, 2026.0, 26.0} <= allowed_numbers(_run())


def test_grounding_does_not_gate_the_pass() -> None:
    task = _task(success=Success(contains=("Cevap",)))
    result = score(task, _run(answer="Cevap: 31 gol.", tool_calls=[_call("sql_query")]), {})
    assert result.grounded is False
    assert result.passed is True
