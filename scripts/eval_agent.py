"""Day 16's acceptance run: 30 tasks, three scores, resumable and re-gradable.

    make eval-agent                       # run what is not cached, then score
    make eval-agent ARGS="--regrade"      # score cached runs only, no model call
    make eval-agent ARGS="--only sql-01,xg-01"
    make eval-agent ARGS="--category methodology"
    make eval-agent ARGS="--force"        # re-run even what is cached (pays again)

Writes reports/agent_eval.md and one JSON per task under
reports/agent_eval/runs/<model>/. The JSON is the point: the model calls are
the only expensive part of this benchmark, and a judge fix should not cost
$0.66 to apply. Day 6 and day 11 both got their largest gains from correcting
the benchmark rather than the system, so the correction loop has to be free.

The gold set is validated before the first call. A typo'd tool name or a
rotten reference query would otherwise read as an agent failure and send you
looking for a prompt bug that is not there.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

from football_ai.agents.config import AgentConfig
from football_ai.agents.config import load as load_agent_config
from football_ai.agents.llm import LiteLLMToolClient
from football_ai.agents.tools import ToolContext
from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, etl_dsn, readonly_dsn
from football_ai.evals.agent.goldset import CATEGORIES, GoldSetError, Task, load, validate
from football_ai.evals.agent.report import gate, scores, to_markdown
from football_ai.evals.agent.runner import RUNS_ROOT, RunStore, facts_for, run_suite
from football_ai.evals.agent.tracking import log_suite
from football_ai.naming import normalize_season
from football_ai.rag.config import load as load_rag_config
from football_ai.tracing import enable as enable_tracing

REPORT_PATH = REPO_ROOT / "reports" / "agent_eval.md"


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


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", default=None, help="comma-separated task ids")
    parser.add_argument("--from", dest="start", default=None, help="resume at this task id")
    parser.add_argument("--category", default=None, help=f"one of {list(CATEGORIES)}")
    parser.add_argument("--model", default=None)
    parser.add_argument("--season", default="2025/26")
    parser.add_argument(
        "--regrade",
        action="store_true",
        help="score cached runs only; never calls a model",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="ignore cached runs and pay for them again",
    )
    parser.add_argument("--no-mlflow", action="store_true")
    parser.add_argument("--report", default=str(REPORT_PATH))
    return parser.parse_args()


def select(tasks: tuple[Task, ...], args: argparse.Namespace) -> list[Task]:
    if args.only:
        wanted = [part.strip() for part in args.only.split(",") if part.strip()]
        by_id = {task.id: task for task in tasks}
        unknown = [name for name in wanted if name not in by_id]
        if unknown:
            raise SystemExit(f"unknown task id(s) {unknown}; available: {[t.id for t in tasks]}")
        return [by_id[name] for name in wanted]
    selected = list(tasks)
    if args.category:
        if args.category not in CATEGORIES:
            raise SystemExit(f"unknown category {args.category!r}; known: {list(CATEGORIES)}")
        selected = [task for task in selected if task.category == args.category]
    if args.start:
        ids = [task.id for task in selected]
        if args.start not in ids:
            raise SystemExit(f"unknown task id {args.start!r}; available: {ids}")
        selected = selected[ids.index(args.start) :]
    return selected


def main() -> int:
    force_utf8()
    args = _parse_args()

    try:
        gold = load()
    except GoldSetError as exc:
        print(f"task file unusable: {exc}")
        return 1

    read_conn = connect(readonly_dsn(), autocommit=True)
    catalog_conn = connect(etl_dsn(), autocommit=True)
    try:
        validation = validate(gold, read_conn)
        if not validation.ok:
            # Before the first model call, on purpose. A rotten reference is
            # reported as a model failure otherwise (day 6).
            print(f"gold set has {len(validation.findings)} finding(s); not running:")
            for finding in validation.findings:
                print(f"  [{finding.task_id}] {finding.problem}")
            return 1

        selected = select(gold.tasks, args)
        config: AgentConfig = load_agent_config()
        season = normalize_season(args.season)
        models = _LazyModels()
        client = LiteLLMToolClient(model=args.model)
        store = RunStore(root=RUNS_ROOT, model=client.model)

        tracing = enable_tracing(tags=["agent-eval", "day16"])
        print(f"model: {client.model}  tasks: {len(selected)}  langfuse: {tracing}")
        if tracing.state == "unavailable":
            print("  (keys are set but the package is missing; the run continues untraced)")
        print()

        def context_factory(task_config: AgentConfig) -> ToolContext:
            return ToolContext(
                read_conn=read_conn,
                catalog_conn=catalog_conn,
                season=season,
                config=task_config,
                embed_fn=models.embed,
                rerank_fn=models.rerank,
                rag_config=models.rag_config,
            )

        suite = run_suite(
            gold,
            selected,
            client=client,
            config=config,
            context_factory=context_factory,
            facts=facts_for(validation),
            store=store,
            force=args.force,
            regrade_only=args.regrade,
            on_event=lambda message: print(message, flush=True),
        )
    finally:
        read_conn.close()
        catalog_conn.close()

    if not suite.scores:
        print("\nno task was scored (nothing cached and nothing run)")
        return 1

    markdown = to_markdown(suite, gold, tracing=str(tracing))
    destination = Path(args.report)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(markdown, encoding="utf-8")

    run_id = None
    if not args.no_mlflow:
        run_id = log_suite(suite, config, run_name=f"day16-{store.model}")

    measured = scores(suite)
    passed, reasons = gate(suite)
    print(f"\nreport -> {destination}")
    if run_id:
        print(f"mlflow run: {run_id}")
    print(f"tool choice:  {measured.tool_choice}  (threshold {suite.thresholds_tool_choice:.0%})")
    print(f"task success: {measured.task_success}  (threshold {suite.thresholds_task_success:.0%})")
    print(f"grounded:     {measured.grounded}  (reported, not gated)")
    for reason in reasons:
        print(f"  - {reason}")
    if suite.stopped:
        print(f"stopped early: {suite.stopped}")
        return 2
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
