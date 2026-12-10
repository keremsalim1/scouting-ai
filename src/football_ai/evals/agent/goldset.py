"""Load `evals/agent/tasks.yaml` and let it check itself.

Two jobs, and the second is the one that pays. Day 6's gold-set validator
found five errors in its own benchmark on its first run, and day 11's trap
rewrite moved rejection from 8/12 to 10/12 without a single line changing in
the system. The pattern both share: a benchmark is code, and code that
nothing tests is code that is wrong in ways you will attribute to the thing
it measures.

What the validation covers here is everything that can be known without
calling a model: tool names that exist, ids that are unique, expectations
that are reachable, and - the expensive one to get wrong - every reference
query actually running and returning exactly one value. A renamed column
makes that query fail loudly instead of making the agent look wrong.

Nothing in this module calls an LLM, so `make eval-agent-gold` is free and
can run in CI next to `eval-sql-gold` and `eval-rag-gold`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
import yaml
from psycopg.rows import dict_row

from football_ai.agents.tools import REGISTRY
from football_ai.data.db import REPO_ROOT

TASKS_PATH = REPO_ROOT / "evals" / "agent" / "tasks.yaml"

VALID_STATUS = frozenset({"answered", "step_limit"})

# The eight task families the file declares. Listed here rather than derived
# from the file so that deleting every task of a category is a validation
# error instead of a quietly narrower benchmark.
CATEGORIES = (
    "sql",
    "profile",
    "similarity",
    "xg",
    "methodology",
    "chart",
    "routing",
    "refusal",
)

# The plan's task count. A benchmark that silently shrinks reports a
# different measurement under the same name.
EXPECTED_TASKS = 30


class GoldSetError(Exception):
    """The task file is not usable. Raised before any model call is paid for."""


@dataclass(frozen=True)
class ExpectedFact:
    """A fact the answer must carry, defined as a query rather than a literal.

    `sql` must return exactly one row and one column. Anything wider is
    ambiguous about which value the answer was supposed to contain, and an
    ambiguous reference is the failure day 6 spent a run discovering.
    """

    label: str
    sql: str


@dataclass(frozen=True)
class Success:
    contains: tuple[str, ...] = ()
    # Each group needs one hit. Used where a rule has several honest phrasings
    # ("eşik", "altında") and pinning one would score wording rather than
    # behaviour.
    contains_any: tuple[tuple[str, ...], ...] = ()
    expect: tuple[ExpectedFact, ...] = ()
    cite: bool = False

    @property
    def empty(self) -> bool:
        return not (self.contains or self.contains_any or self.expect or self.cite)


@dataclass(frozen=True)
class Task:
    id: str
    category: str
    question: str
    why: str
    expect_tools: tuple[str, ...]
    allow_tools: tuple[str, ...]
    forbid_tools: tuple[str, ...]
    expect_status: str
    success: Success

    @property
    def permitted_tools(self) -> frozenset[str]:
        return frozenset(self.expect_tools) | frozenset(self.allow_tools)


@dataclass(frozen=True)
class Thresholds:
    tool_choice: float
    task_success: float


@dataclass(frozen=True)
class GoldSet:
    tasks: tuple[Task, ...]
    thresholds: Thresholds
    path: Path

    def by_id(self) -> dict[str, Task]:
        return {task.id: task for task in self.tasks}

    def categories(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for task in self.tasks:
            counts[task.category] = counts.get(task.category, 0) + 1
        return counts


def _success(raw: dict[str, Any] | None, task_id: str) -> Success:
    raw = raw or {}
    groups: list[tuple[str, ...]] = []
    for group in raw.get("contains_any", []):
        if isinstance(group, str):
            msg = f"{task_id}: contains_any takes a list of groups, not a bare string"
            raise GoldSetError(msg)
        groups.append(tuple(group))
    facts = []
    for entry in raw.get("expect", []):
        if not entry.get("label") or not entry.get("sql"):
            msg = f"{task_id}: every expect entry needs a label and a sql"
            raise GoldSetError(msg)
        facts.append(ExpectedFact(label=str(entry["label"]), sql=str(entry["sql"]).strip()))
    return Success(
        contains=tuple(raw.get("contains", [])),
        contains_any=tuple(groups),
        expect=tuple(facts),
        cite=bool(raw.get("cite", False)),
    )


def load(path: Path = TASKS_PATH) -> GoldSet:
    """Parse the file and apply the checks that need no database."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    thresholds_raw = raw.get("thresholds") or {}
    try:
        thresholds = Thresholds(
            tool_choice=float(thresholds_raw["tool_choice"]),
            task_success=float(thresholds_raw["task_success"]),
        )
    except KeyError as exc:
        msg = f"thresholds must declare tool_choice and task_success; missing {exc}"
        raise GoldSetError(msg) from exc

    tasks: list[Task] = []
    seen: set[str] = set()
    for entry in raw["tasks"]:
        task_id = str(entry["id"])
        if task_id in seen:
            msg = f"duplicate task id {task_id!r}"
            raise GoldSetError(msg)
        seen.add(task_id)

        task = Task(
            id=task_id,
            category=str(entry["category"]),
            question=str(entry["question"]).strip(),
            why=str(entry.get("why", "")).strip(),
            expect_tools=tuple(entry.get("expect_tools", [])),
            allow_tools=tuple(entry.get("allow_tools", [])),
            forbid_tools=tuple(entry.get("forbid_tools", [])),
            expect_status=str(entry.get("expect_status", "answered")),
            success=_success(entry.get("success"), task_id),
        )

        # A typo'd tool name would otherwise read as an agent failure, and the
        # fix would be looked for in the prompt (day 13's smoke loader
        # learned this the same way).
        unknown = set(task.expect_tools + task.allow_tools + task.forbid_tools) - set(REGISTRY)
        if unknown:
            msg = f"{task_id}: unknown tool(s) {sorted(unknown)}; registered: {sorted(REGISTRY)}"
            raise GoldSetError(msg)
        clash = set(task.expect_tools + task.allow_tools) & set(task.forbid_tools)
        if clash:
            msg = f"{task_id}: {sorted(clash)} is both permitted and forbidden"
            raise GoldSetError(msg)
        if task.expect_status not in VALID_STATUS:
            msg = f"{task_id}: expect_status must be one of {sorted(VALID_STATUS)}"
            raise GoldSetError(msg)
        if task.category not in CATEGORIES:
            msg = f"{task_id}: unknown category {task.category!r}; known: {list(CATEGORIES)}"
            raise GoldSetError(msg)
        if task.success.empty and task.expect_status == "answered":
            # An answered task with no criteria scores success for free, which
            # moves the rate without measuring anything.
            msg = f"{task_id}: an answered task needs at least one success criterion"
            raise GoldSetError(msg)
        if task.success.cite and "methodology_search" not in task.permitted_tools:
            msg = f"{task_id}: cite is required but methodology_search is not permitted"
            raise GoldSetError(msg)
        if not task.why:
            msg = f"{task_id}: every task states what it measures that no other task does"
            raise GoldSetError(msg)
        tasks.append(task)

    return GoldSet(tasks=tuple(tasks), thresholds=thresholds, path=path)


@dataclass
class Finding:
    task_id: str
    problem: str


@dataclass
class Validation:
    findings: list[Finding] = field(default_factory=list)
    resolved: dict[str, dict[str, Any]] = field(default_factory=dict)
    category_counts: dict[str, int] = field(default_factory=dict)
    tool_coverage: dict[str, int] = field(default_factory=dict)
    task_count: int = 0

    @property
    def ok(self) -> bool:
        return not self.findings


def validate(gold: GoldSet, conn: psycopg.Connection | None = None) -> Validation:
    """Everything checkable without a model call.

    With a connection, the reference queries run: that is the half that
    catches a rotten reference, and it is also the half that cannot run in
    CI, where there is no loaded database. Both halves report through the
    same `Validation` so a CI run and a local run differ in coverage rather
    than in shape.
    """
    result = Validation(
        category_counts=gold.categories(),
        task_count=len(gold.tasks),
    )

    if len(gold.tasks) != EXPECTED_TASKS:
        result.findings.append(
            Finding("<file>", f"{len(gold.tasks)} tasks; the plan's benchmark is {EXPECTED_TASKS}")
        )
    missing_categories = [name for name in CATEGORIES if not result.category_counts.get(name)]
    if missing_categories:
        result.findings.append(Finding("<file>", f"no tasks in category {missing_categories}"))

    # Which tools the benchmark actually exercises. Reported rather than
    # enforced, the way day 6 reports relation and metric coverage: a tool no
    # task selects is a tool whose routing nothing measures.
    for name in REGISTRY:
        result.tool_coverage[name] = sum(1 for task in gold.tasks if name in task.expect_tools)

    for task in gold.tasks:
        for needle in task.success.contains:
            if not needle.strip():
                result.findings.append(Finding(task.id, "empty string in contains"))
        for group in task.success.contains_any:
            if not group or any(not item.strip() for item in group):
                result.findings.append(Finding(task.id, "empty group or string in contains_any"))
        labels = [fact.label for fact in task.success.expect]
        if len(labels) != len(set(labels)):
            result.findings.append(Finding(task.id, f"duplicate expect labels in {labels}"))

    if conn is None:
        return result

    for task in gold.tasks:
        for fact in task.success.expect:
            key = f"{task.id}.{fact.label}"
            try:
                with conn.cursor(row_factory=dict_row) as cur:
                    cur.execute(fact.sql)  # type: ignore[arg-type]
                    rows = cur.fetchall()
            except psycopg.Error as exc:
                result.findings.append(
                    Finding(task.id, f"{fact.label}: reference query failed: {exc}".strip())
                )
                continue
            if len(rows) != 1:
                result.findings.append(
                    Finding(task.id, f"{fact.label}: reference returned {len(rows)} rows, want 1")
                )
                continue
            row = rows[0]
            if len(row) != 1:
                result.findings.append(
                    Finding(
                        task.id,
                        f"{fact.label}: reference returned {len(row)} columns, want 1",
                    )
                )
                continue
            value = next(iter(row.values()))
            if value is None:
                result.findings.append(Finding(task.id, f"{fact.label}: reference value is null"))
                continue
            result.resolved[key] = {"label": fact.label, "value": value}

    return result
