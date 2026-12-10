"""The smoke file validates itself, and the checker is tested on fake runs.

Day 6's rule, applied one layer up: a broken expectation gets reported as a
model failure and sends you looking for a prompt bug that does not exist. So
the case file is parsed and cross-checked against the live tool registry here
- free, no model, runnable in CI - and the pass/fail logic is exercised
against hand-built `AgentRun`s.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from agent_smoke import Case, check, load_cases

from football_ai.agents.state import AgentRun, ToolCallRecord
from football_ai.agents.tools import REGISTRY


def _run(**overrides: object) -> AgentRun:
    base = {
        "question": "q",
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


def _call(name: str) -> ToolCallRecord:
    return ToolCallRecord(step=1, name=name, arguments={}, ok=True, result="{}", elapsed_s=0.1)


def test_the_shipped_file_covers_every_path_plus_the_step_limit() -> None:
    cases = load_cases()
    ids = [case.id for case in cases]
    # Day 13 shipped ten plus the step limit; day 15 added one case per new
    # tool, because a tool nothing smoke-tests is a tool whose wiring nothing
    # checks.
    assert len(ids) == 13, ids
    # The plan's acceptance criterion is two things: the smoke questions pass,
    # and the step limit fails in a controlled way. That last case is the
    # second half, and it is the only one allowed to expect a non-answer.
    limit_cases = [case for case in cases if case.expect_status == "step_limit"]
    assert [case.id for case in limit_cases] == ["step_limit"]
    assert limit_cases[0].max_steps == 1


def test_every_case_is_documented_and_targets_a_registered_tool() -> None:
    for case in load_cases():
        assert case.question.strip()
        assert case.why.strip(), f"{case.id} does not say which path it covers"
        for name in case.expect_tools + case.forbid_tools:
            assert name in REGISTRY


def test_every_tool_is_expected_by_at_least_one_case() -> None:
    """Coverage is reported, not assumed.

    Day 11 printed its relation and metric coverage rather than enforcing it;
    here the set is small enough to require, and a tool nothing smoke-tests is
    a tool whose wiring nothing checks.
    """
    expected = {name for case in load_cases() for name in case.expect_tools}
    assert expected == set(REGISTRY)


def test_unknown_tool_names_in_a_case_are_refused(tmp_path: object) -> None:
    from pathlib import Path

    path = Path(str(tmp_path)) / "smoke.yaml"
    path.write_text(
        "version: 1\ncases:\n  - id: x\n    question: q\n    expect_tools: [heatmap]\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="unknown tool"):
        load_cases(path)


def test_duplicate_case_ids_are_refused(tmp_path: object) -> None:
    from pathlib import Path

    path = Path(str(tmp_path)) / "smoke.yaml"
    path.write_text(
        "version: 1\ncases:\n  - id: x\n    question: a\n  - id: x\n    question: b\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate case id"):
        load_cases(path)


def test_a_matching_run_passes() -> None:
    case = Case(id="c", question="q", expect_tools=("player_profile",), must_contain=("dakika",))
    run = _run(answer="1800 dakika oynadı.", tool_calls=[_call("player_profile")])
    assert check(case, run) == []


def test_a_missing_tool_is_reported_with_what_was_called_instead() -> None:
    case = Case(id="c", question="q", expect_tools=("player_profile",))
    failures = check(case, _run(tool_calls=[_call("sql_query")]))
    assert any("tools not called" in failure for failure in failures)
    assert any("sql_query" in failure for failure in failures)


def test_a_forbidden_tool_is_reported() -> None:
    case = Case(id="c", question="q", forbid_tools=("similar_players",))
    failures = check(case, _run(tool_calls=[_call("similar_players")]))
    assert any("should not have been called" in failure for failure in failures)


def test_an_empty_answer_never_passes() -> None:
    # An answerless success is the failure mode the whole project is built
    # against: silence that reads as agreement.
    failures = check(Case(id="c", question="q"), _run(answer="   "))
    assert any("empty answer" in failure for failure in failures)


def test_a_missing_mandatory_sentence_is_reported() -> None:
    case = Case(id="c", question="q", must_contain=("oyuncu kalitesi değildir",))
    failures = check(case, _run(answer="İşte benzer oyuncular."))
    assert any("does not mention" in failure for failure in failures)


def test_the_step_limit_case_passes_only_when_the_loop_actually_halted() -> None:
    case = Case(id="step_limit", question="q", expect_status="step_limit")
    halted = _run(status="step_limit", answer=None, error="budget", steps_used=1, max_steps=1)
    assert check(case, halted) == []
    # An answer where the limit was expected is a failure of the test's
    # premise, not a success: the case is there to prove the halt works.
    assert check(case, _run()) != []


def test_a_run_that_outran_its_budget_fails_even_if_it_answered() -> None:
    # Defence against the budget being counted in the wrong place: an answer
    # that cost seven rounds on a six-round budget is not a pass.
    failures = check(Case(id="c", question="q"), _run(steps_used=7, max_steps=6))
    assert any("over a budget" in failure for failure in failures)


def test_must_cite_fails_on_an_abstention_however_fluent_the_answer() -> None:
    """The first smoke run's actual failure, pinned.

    The model translated the query to "pressure data", retrieval abstained
    (0.0544 against a 0.0753 threshold), and the answer was a fluent "there
    is no record of that" about something the corpus states outright. A
    keyword check on the answer passes that; a check on whether anything was
    retrieved does not.
    """
    case = Case(id="c", question="q", must_cite=True)
    abstained = ToolCallRecord(
        step=1,
        name="methodology_search",
        arguments={"query": "pressure data"},
        ok=True,
        result='{"abstained": true, "abstain_reason": "eşik altı", "passages": []}',
        elapsed_s=1.0,
    )
    failures = check(
        case,
        _run(answer="Bilgi tabanımızda bu konuda kayıt bulunmamaktadır.", tool_calls=[abstained]),
    )
    assert any("every methodology_search abstained" in failure for failure in failures)
    assert any("eşik altı" in failure for failure in failures)


def test_must_cite_passes_when_passages_came_back() -> None:
    case = Case(id="c", question="q", must_cite=True)
    cited = ToolCallRecord(
        step=1,
        name="methodology_search",
        arguments={"query": "pres verisi var mı?"},
        ok=True,
        result='{"abstained": false, "passages": [{"title": "Kapsam ve sınırlar"}]}',
        elapsed_s=1.0,
    )
    assert check(case, _run(answer="Pres verisi yok.", tool_calls=[cited])) == []


def test_must_cite_fails_when_retrieval_was_never_called() -> None:
    failures = check(Case(id="c", question="q", must_cite=True), _run())
    assert any("no successful methodology_search" in failure for failure in failures)


def test_the_step_limit_case_also_caps_parallel_calls() -> None:
    """Why the eleventh case needs two overrides, not one.

    The budget counts rounds. A model that asks for three tools in one turn
    spends one round, so `max_steps: 1` alone cannot be exceeded by asking
    for more things - the first attempt at this case came back answered for
    exactly that reason.
    """
    case = next(case for case in load_cases() if case.id == "step_limit")
    assert case.max_steps == 1
    assert case.max_calls_per_step == 1
