"""Run the task file through the agent, and keep every run on disk.

The one design decision that matters here is that **running and grading are
separate steps**. Each `AgentRun` is written to
`reports/agent_eval/runs/<model>/<task>.json` as it completes, and grading
reads those files. So a flaw found in the judge is fixed and re-scored for
nothing.

That is not a convenience. Day 6's accuracy went 66.7% -> 80.6% by fixing the
judge and 80.6% -> 86.1% by changing the model; day 11's trap rejection went
8/12 -> 10/12 with no change to the system at all. The largest measured gains
in this project came from correcting benchmarks, and a benchmark that costs
$0.66 to re-read is a benchmark you correct less often than you should.

A cached run is also the only honest way to resume. The free tier allows
around 20 requests a day and one task can use three or four, so a 30-task run
can stop halfway; `QuotaExhausted` stops it, the finished runs stay on disk,
and the next invocation picks up where it left off instead of paying twice.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from football_ai.agents.config import AgentConfig
from football_ai.agents.graph import MODEL_CALL_FAILED, run_agent
from football_ai.agents.llm import LiteLLMToolClient, ToolCallingUnsupported
from football_ai.agents.state import AgentRun
from football_ai.agents.tools import ToolContext
from football_ai.data.db import REPO_ROOT
from football_ai.evals.agent.goldset import GoldSet, Task, Validation
from football_ai.evals.agent.judge import TaskScore, score
from football_ai.sql_agent.generate import QuotaExhausted

RUNS_ROOT = REPO_ROOT / "reports" / "agent_eval" / "runs"


def model_slug(model: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-._" else "-" for ch in model)


@dataclass
class RunStore:
    """Where the paid half of this benchmark is kept."""

    root: Path
    model: str

    @property
    def directory(self) -> Path:
        return self.root / model_slug(self.model)

    def path(self, task_id: str) -> Path:
        return self.directory / f"{task_id}.json"

    def load(self, task_id: str) -> AgentRun | None:
        path = self.path(task_id)
        if not path.exists():
            return None
        return AgentRun.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, task_id: str, run: AgentRun) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.path(task_id).write_text(run.model_dump_json(indent=2), encoding="utf-8")


def facts_for(validation: Validation) -> dict[str, dict[str, object]]:
    """Reference values grouped by task: `{task_id: {label: value}}`."""
    grouped: dict[str, dict[str, object]] = {}
    for key, entry in validation.resolved.items():
        task_id = key.rsplit(".", 1)[0]
        grouped.setdefault(task_id, {})[str(entry["label"])] = entry["value"]
    return grouped


@dataclass
class SuiteResult:
    model: str
    scores: list[TaskScore]
    thresholds_tool_choice: float
    thresholds_task_success: float
    total_tasks: int
    cached: int = 0
    executed: int = 0
    stopped: str | None = None
    # Tasks whose model call never came back. Not scored and not cached: they
    # measure the connection, not the agent (day 6's infra_error rule).
    infra_errors: list[str] = field(default_factory=list)
    retries_used: int = 0
    dropped_parameters: list[str] = field(default_factory=list)
    generated_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    wall_clock_s: float = 0.0

    @property
    def attempted(self) -> int:
        return len(self.scores)


ContextFactory = Callable[[AgentConfig], ToolContext]


def run_suite(
    gold: GoldSet,
    tasks: Iterable[Task],
    *,
    client: LiteLLMToolClient,
    config: AgentConfig,
    context_factory: ContextFactory,
    facts: dict[str, dict[str, object]],
    store: RunStore,
    force: bool = False,
    regrade_only: bool = False,
    on_event: Callable[[str], None] = lambda _message: None,
) -> SuiteResult:
    """Execute (or re-read) each task and score it.

    `regrade_only` never calls a model: a task with no cached run is skipped
    rather than paid for, which is what makes judge fixes free.
    """
    selected = list(tasks)
    result = SuiteResult(
        model=client.model,
        scores=[],
        thresholds_tool_choice=gold.thresholds.tool_choice,
        thresholds_task_success=gold.thresholds.task_success,
        total_tasks=len(selected),
    )
    started = time.perf_counter()

    for index, task in enumerate(selected, start=1):
        cached = None if force else store.load(task.id)
        if cached is not None:
            run = cached
            result.cached += 1
            on_event(f"[{index}/{len(selected)}] {task.id}: cached")
        elif regrade_only:
            on_event(f"[{index}/{len(selected)}] {task.id}: no cached run, skipped")
            continue
        else:
            on_event(f"[{index}/{len(selected)}] {task.id}: {task.question}")
            task_config = config
            ctx = context_factory(task_config)
            try:
                run = run_agent(task.question, ctx=ctx, client=client, config=task_config)
            except QuotaExhausted as exc:
                result.stopped = f"daily quota exhausted at `{task.id}`: {exc}"
                on_event(f"  quota exhausted - stopping, cached runs are kept ({exc})")
                break
            except ToolCallingUnsupported as exc:
                result.stopped = f"model cannot call tools: {exc}"
                on_event(f"  {exc}")
                break
            if run.status == "failed" and (run.error or "").startswith(MODEL_CALL_FAILED):
                result.infra_errors.append(task.id)
                on_event(f"  not scored: {run.error}")
                continue
            store.save(task.id, run)
            result.executed += 1

        task_score = score(task, run, facts.get(task.id, {}))
        result.scores.append(task_score)
        on_event(
            f"  -> tool_choice={'ok' if task_score.tool_choice else 'FAIL'} "
            f"task_success={'ok' if task_score.task_success else 'FAIL'} "
            f"grounded={'ok' if task_score.grounded else 'FAIL'} "
            f"rounds={run.steps_used}/{run.max_steps} {run.elapsed_s:.1f}s"
        )
        for failure in task_score.tool_failures + task_score.success_failures:
            on_event(f"     - {failure}")
        if task_score.unsupported:
            on_event(f"     - unsupported numbers: {task_score.unsupported}")

    result.wall_clock_s = time.perf_counter() - started
    result.retries_used = client.retries_used
    result.dropped_parameters = list(client.dropped_parameters)
    return result
