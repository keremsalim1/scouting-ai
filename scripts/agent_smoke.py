"""Day 13's acceptance run: ten smoke questions plus the step limit.

    make agent-smoke
    make agent-smoke ARGS="--only similar_players,step_limit"
    make agent-smoke ARGS="--from multi_tool"

Writes reports/agent_smoke.md. Costs real model calls, so it is resumable:
the free tier's daily allowance is around 20 requests and one case can use
three or four (the agent's own turns, plus text-to-SQL's inside `sql_query`).
Day 6 lost a whole run to this - five questions burned the allowance on
timeout retries and the remaining eleven hammered a 429 that had already said
it needed half a day. So `QuotaExhausted` stops the run, keeps what it has,
and the report says where it stopped.

The checks are coarse on purpose. "Did it pick the right tool and did the
answer carry the project's mandatory rules" is a wiring question. Whether the
prose is any good is a judged criterion, and judged criteria belong to day 16
and 17 where there is a rubric behind them.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from football_ai.agents.config import AgentConfig
from football_ai.agents.config import load as load_agent_config
from football_ai.agents.graph import run_agent, trace_lines
from football_ai.agents.llm import LiteLLMToolClient, ToolCallingUnsupported
from football_ai.agents.state import AgentRun
from football_ai.agents.tools import REGISTRY, ToolContext
from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, etl_dsn, readonly_dsn
from football_ai.naming import normalize_season
from football_ai.rag.config import load as load_rag_config
from football_ai.sql_agent.generate import QuotaExhausted

SMOKE_PATH = REPO_ROOT / "evals" / "agent" / "smoke.yaml"
REPORT_PATH = REPO_ROOT / "reports" / "agent_smoke.md"


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    why: str = ""
    expect_tools: tuple[str, ...] = ()
    forbid_tools: tuple[str, ...] = ()
    expect_status: str = "answered"
    must_contain: tuple[str, ...] = ()
    must_cite: bool = False
    max_steps: int | None = None
    max_calls_per_step: int | None = None


@dataclass
class Outcome:
    case: Case
    run: AgentRun | None
    failures: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return self.run is not None and not self.failures


def load_cases(path: Path = SMOKE_PATH) -> list[Case]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases: list[Case] = []
    seen: set[str] = set()
    for entry in raw["cases"]:
        case = Case(
            id=entry["id"],
            question=entry["question"],
            why=entry.get("why", ""),
            expect_tools=tuple(entry.get("expect_tools", [])),
            forbid_tools=tuple(entry.get("forbid_tools", [])),
            expect_status=entry.get("expect_status", "answered"),
            must_contain=tuple(entry.get("must_contain", [])),
            must_cite=bool(entry.get("must_cite", False)),
            max_steps=entry.get("max_steps"),
            max_calls_per_step=entry.get("max_calls_per_step"),
        )
        # Validated before a single model call: a typo'd tool name in the
        # expectations would otherwise read as an agent failure, and the fix
        # would be looked for in the prompt.
        unknown = set(case.expect_tools + case.forbid_tools) - set(REGISTRY)
        if unknown:
            msg = f"{case.id}: unknown tool(s) {sorted(unknown)}; registered: {sorted(REGISTRY)}"
            raise ValueError(msg)
        if case.expect_status not in {"answered", "step_limit"}:
            msg = f"{case.id}: expect_status must be answered or step_limit"
            raise ValueError(msg)
        if case.id in seen:
            msg = f"duplicate case id {case.id!r}"
            raise ValueError(msg)
        seen.add(case.id)
        cases.append(case)
    return cases


def _cited(result: str) -> bool:
    """Did this methodology_search come back with passages to cite?"""
    try:
        payload = json.loads(result)
    except json.JSONDecodeError:
        return False
    return not payload.get("abstained", True) and bool(payload.get("passages"))


def _abstain_reason(result: str) -> str:
    try:
        return json.loads(result).get("abstain_reason") or "no reason given"
    except json.JSONDecodeError:
        return "result was not JSON"


def check(case: Case, run: AgentRun) -> list[str]:
    failures: list[str] = []
    used = set(run.tools_used)

    if run.status != case.expect_status:
        failures.append(f"status {run.status} (expected {case.expect_status}): {run.error}")
    missing = [name for name in case.expect_tools if name not in used]
    if missing:
        failures.append(f"tools not called: {missing}; called {sorted(used) or 'none'}")
    forbidden = [name for name in case.forbid_tools if name in used]
    if forbidden:
        failures.append(f"tools that should not have been called: {forbidden}")

    if case.expect_status == "answered":
        answer = run.answer or ""
        if not answer.strip():
            failures.append("empty answer")
        for needle in case.must_contain:
            if needle.casefold() not in answer.casefold():
                failures.append(f"answer does not mention {needle!r}")
    if case.must_cite:
        # Structural, not wording. A cited refusal fails in two different
        # ways and they have different fixes (D-037): abstaining is threshold
        # calibration, answering without the scope passage is ranking. Asking
        # whether the answer contains the word "yok" would miss both - the
        # first smoke run produced a perfectly fluent "there is no record of
        # that" written over an abstention about something the corpus states
        # outright.
        retrievals = [
            record
            for record in run.tool_calls
            if record.name == "methodology_search" and record.ok and record.result
        ]
        if not retrievals:
            failures.append("no successful methodology_search to cite from")
        elif not any(_cited(record.result or "") for record in retrievals):
            reasons = [_abstain_reason(record.result or "") for record in retrievals]
            failures.append(f"every methodology_search abstained: {reasons}")
    if run.steps_used > run.max_steps:
        failures.append(f"used {run.steps_used} rounds over a budget of {run.max_steps}")
    return failures


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default=None, help="comma-separated case ids")
    parser.add_argument("--from", dest="start", default=None, help="resume at this case id")
    parser.add_argument("--model", default=None)
    parser.add_argument("--season", default="2025/26")
    parser.add_argument(
        "--report",
        default=str(REPORT_PATH),
        help="markdown written here; an existing file is replaced",
    )
    return parser.parse_args()


class _LazyModels:
    """bge-m3 and the reranker, built on first use (~600 MB)."""

    def __init__(self) -> None:
        self.rag_config = load_rag_config()
        self._embedder: Any = None
        self._reranker: Any = None

    def embed(self, texts: list[str]) -> Any:
        if self._embedder is None:
            from football_ai.rag.embeddings import Embedder

            self._embedder = Embedder()
        return self._embedder.embed(texts)

    def rerank(self, query: str, passages: list[str]) -> Any:
        if self._reranker is None:
            from football_ai.rag.rerank import Reranker

            self._reranker = Reranker(model_name=self.rag_config.rerank_model)
        return self._reranker.score(query, passages)


def select(cases: list[Case], args: argparse.Namespace) -> list[Case]:
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        by_id = {case.id: case for case in cases}
        unknown = [name for name in wanted if name not in by_id]
        if unknown:
            msg = f"unknown case id(s) {unknown}; available: {[case.id for case in cases]}"
            raise SystemExit(msg)
        return [by_id[name] for name in wanted]
    if args.start:
        ids = [case.id for case in cases]
        if args.start not in ids:
            msg = f"unknown case id {args.start!r}; available: {ids}"
            raise SystemExit(msg)
        return cases[ids.index(args.start) :]
    return cases


def _render(
    outcomes: list[Outcome], *, model: str, config: AgentConfig, stopped: str | None
) -> str:
    attempted = [outcome for outcome in outcomes if outcome.run is not None]
    passed = [outcome for outcome in attempted if outcome.ok]
    lines = [
        "# Agent smoke run (day 13)",
        "",
        f"- generated: {datetime.now(UTC).isoformat(timespec='seconds')}",
        f"- model: `{model}`",
        f"- tool budget: {config.max_steps} rounds, {config.max_calls_per_step} calls per round",
        f"- registered tools: {', '.join(sorted(REGISTRY))}",
        f"- **passed: {len(passed)}/{len(attempted)} attempted** "
        f"({len(outcomes)} cases in the file)",
    ]
    if stopped:
        lines.append(f"- **stopped early: {stopped}**")
    total_prompt = sum(o.run.prompt_tokens for o in attempted)
    total_completion = sum(o.run.completion_tokens for o in attempted)
    total_seconds = sum(o.run.elapsed_s for o in attempted)
    lines += [
        f"- tokens: {total_prompt} prompt + {total_completion} completion",
        f"- wall clock: {total_seconds:.0f} s",
        "",
        "| case | status | tools | rounds | s | result |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for outcome in outcomes:
        if outcome.run is None:
            lines.append(f"| `{outcome.case.id}` | not run | - | - | - | skipped |")
            continue
        run = outcome.run
        tools = ", ".join(run.tools_used) or "-"
        verdict = "pass" if outcome.ok else "FAIL"
        lines.append(
            f"| `{outcome.case.id}` | {run.status} | {tools} | "
            f"{run.steps_used}/{run.max_steps} | {run.elapsed_s:.1f} | {verdict} |"
        )

    lines += ["", "## Cases", ""]
    for outcome in outcomes:
        lines.append(f"### `{outcome.case.id}`")
        lines.append("")
        lines.append(f"**Soru:** {outcome.case.question}")
        lines.append("")
        if outcome.case.why:
            lines.append(f"*Why this case exists:* {outcome.case.why.strip()}")
            lines.append("")
        if outcome.run is None:
            lines += ["Not run.", ""]
            continue
        if outcome.failures:
            lines.append("**FAIL**")
            lines += [f"- {failure}" for failure in outcome.failures]
            lines.append("")
        trace = trace_lines(outcome.run) or ["  (no tool calls)"]
        lines += ["Trace:", "", "```", *trace, "```", ""]
        if outcome.run.answer:
            lines += ["**Cevap:**", "", outcome.run.answer.strip(), ""]
        else:
            lines += [f"**No answer:** {outcome.run.error}", ""]
    return "\n".join(lines) + "\n"


def main() -> int:
    force_utf8()
    args = _parse_args()
    cases = select(load_cases(), args)
    base_config = load_agent_config()
    season = normalize_season(args.season)
    models = _LazyModels()

    read_conn = connect(readonly_dsn(), autocommit=True)
    catalog_conn = connect(etl_dsn(), autocommit=True)
    outcomes: list[Outcome] = [Outcome(case=case, run=None) for case in cases]
    stopped: str | None = None
    # One client across the run, so the token and retry counters add up to the
    # run's real cost rather than per-question fragments.
    client = LiteLLMToolClient(model=args.model)

    print(f"model: {client.model}  cases: {len(cases)}\n")
    try:
        for index, case in enumerate(cases):
            overrides = {
                field: value
                for field, value in (
                    ("max_steps", case.max_steps),
                    ("max_calls_per_step", case.max_calls_per_step),
                )
                if value is not None
            }
            config = dataclasses.replace(base_config, **overrides) if overrides else base_config
            ctx = ToolContext(
                read_conn=read_conn,
                catalog_conn=catalog_conn,
                season=season,
                config=config,
                embed_fn=models.embed,
                rerank_fn=models.rerank,
                rag_config=models.rag_config,
            )
            print(f"[{index + 1}/{len(cases)}] {case.id}: {case.question}")
            try:
                run = run_agent(case.question, ctx=ctx, client=client, config=config)
            except QuotaExhausted as exc:
                stopped = f"daily quota exhausted at `{case.id}`: {exc}"
                print(f"  quota exhausted - stopping. Resume with --from {case.id}")
                break
            except ToolCallingUnsupported as exc:
                stopped = f"model cannot call tools: {exc}"
                print(f"  {exc}")
                break

            failures = check(case, run)
            outcomes[index] = Outcome(case=case, run=run, failures=failures)
            for line in trace_lines(run):
                print(line)
            mark = "pass" if not failures else "FAIL"
            print(
                f"  -> {mark}  status={run.status} rounds={run.steps_used}/{run.max_steps} "
                f"{run.elapsed_s:.1f}s tokens={run.prompt_tokens}+{run.completion_tokens}"
            )
            for failure in failures:
                print(f"     - {failure}")
            print()
    finally:
        read_conn.close()
        catalog_conn.close()

    report = _render(outcomes, model=client.model, config=base_config, stopped=stopped)
    destination = Path(args.report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(report, encoding="utf-8")

    attempted = [outcome for outcome in outcomes if outcome.run is not None]
    passed = [outcome for outcome in attempted if outcome.ok]
    print(f"{len(passed)}/{len(attempted)} attempted cases passed -> {destination}")
    if client.retries_used:
        print(f"provider retries: {client.retries_used}")
    if client.dropped_parameters:
        print(f"dropped parameters: {', '.join(client.dropped_parameters)}")
    print(
        "tokens: "
        + json.dumps(
            {
                "prompt": sum(o.run.prompt_tokens for o in attempted),
                "completion": sum(o.run.completion_tokens for o in attempted),
            }
        )
    )

    if stopped:
        return 2
    return 0 if len(passed) == len(outcomes) else 1


if __name__ == "__main__":
    sys.exit(main())
