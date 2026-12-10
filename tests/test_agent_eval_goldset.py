"""The shipped task file, and the loader's refusals.

The reference queries need a database and live in
tests/test_agent_eval_goldset_db.py. Everything here is free.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from football_ai.agents.tools import REGISTRY
from football_ai.evals.agent.goldset import (
    CATEGORIES,
    EXPECTED_TASKS,
    GoldSetError,
    load,
    validate,
)


def _write(tmp_path: Path, tasks: list[dict], **extra: object) -> Path:
    payload = {
        "version": 1,
        "thresholds": {"tool_choice": 0.85, "task_success": 0.70},
        "tasks": tasks,
        **extra,
    }
    path = tmp_path / "tasks.yaml"
    path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    return path


def _task(**overrides: object) -> dict:
    base: dict = {
        "id": "t-01",
        "category": "sql",
        "question": "Soru?",
        "why": "Because nothing else covers it.",
        "expect_tools": ["sql_query"],
        "success": {"contains": ["x"]},
    }
    return {**base, **overrides}


# --------------------------------------------------------------- shipped file


def test_the_shipped_file_has_the_plans_thirty_tasks_in_eight_categories() -> None:
    gold = load()
    assert len(gold.tasks) == EXPECTED_TASKS
    assert set(gold.categories()) == set(CATEGORIES)
    assert gold.thresholds.tool_choice == 0.85
    assert gold.thresholds.task_success == 0.70


def test_the_shipped_file_passes_its_own_structural_validation() -> None:
    result = validate(load(), conn=None)
    assert result.ok, [(f.task_id, f.problem) for f in result.findings]


def test_every_registered_tool_is_expected_by_at_least_one_task() -> None:
    # A tool no task selects is a tool whose routing nothing measures. Day 15
    # added two tools to the loop; this is what keeps a third from arriving
    # unmeasured.
    result = validate(load(), conn=None)
    assert sorted(result.tool_coverage) == sorted(REGISTRY)
    assert [name for name, count in result.tool_coverage.items() if count == 0] == []


def test_no_reference_query_ranks_vectors() -> None:
    # Ranking vectors in SQL re-implements `similar_players`, and the two
    # disagreed on the first attempt (hand cosine put Locatelli first at
    # 0.729; the tool returns Pedri at 0.619, because `role` is applied at
    # query time with D-032's sqrt correction). A reference that is a second
    # implementation of the thing it judges reports its own bugs as model
    # failures. Counting a population is fine; ordering one is not.
    for task in load().tasks:
        for fact in task.success.expect:
            lowered = fact.sql.casefold()
            assert "<=>" not in lowered, f"{task.id}.{fact.label} ranks vectors"
            assert ".vec" not in lowered, f"{task.id}.{fact.label} reads the vector column"


# ------------------------------------------------------------------ refusals


def test_an_unknown_tool_name_is_refused_before_any_model_call(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(expect_tools=["sql_quary"])])
    with pytest.raises(GoldSetError, match="unknown tool"):
        load(path)


def test_a_tool_cannot_be_permitted_and_forbidden_at_once(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(expect_tools=["sql_query"], forbid_tools=["sql_query"])])
    with pytest.raises(GoldSetError, match="both permitted and forbidden"):
        load(path)


def test_duplicate_ids_are_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(), _task()])
    with pytest.raises(GoldSetError, match="duplicate task id"):
        load(path)


def test_an_answered_task_without_criteria_is_refused(tmp_path: Path) -> None:
    # It would score success for free, moving the rate without measuring.
    path = _write(tmp_path, [_task(success={})])
    with pytest.raises(GoldSetError, match="at least one success criterion"):
        load(path)


def test_requiring_a_citation_without_permitting_retrieval_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(success={"cite": True})])
    with pytest.raises(GoldSetError, match="methodology_search is not permitted"):
        load(path)


def test_contains_any_takes_groups_not_a_bare_string(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(success={"contains_any": "dakika"})])
    with pytest.raises(GoldSetError, match="list of groups"):
        load(path)


def test_an_expect_entry_needs_both_a_label_and_a_query(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(success={"expect": [{"label": "goals"}]})])
    with pytest.raises(GoldSetError, match="label and a sql"):
        load(path)


def test_a_task_without_a_why_is_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task(why="")])
    with pytest.raises(GoldSetError, match="what it measures"):
        load(path)


def test_missing_thresholds_are_refused(tmp_path: Path) -> None:
    path = _write(tmp_path, [_task()])
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    del payload["thresholds"]["task_success"]
    path.write_text(yaml.safe_dump(payload, allow_unicode=True), encoding="utf-8")
    with pytest.raises(GoldSetError, match="task_success"):
        load(path)


def test_a_shrunken_file_is_a_finding_not_a_narrower_benchmark(tmp_path: Path) -> None:
    result = validate(load(_write(tmp_path, [_task()])), conn=None)
    assert not result.ok
    problems = " ".join(finding.problem for finding in result.findings)
    assert "1 tasks" in problems
    assert "no tasks in category" in problems
