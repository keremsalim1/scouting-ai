"""Run the three-mode RAG retrieval ablation and report the acceptance numbers.

    make eval-rag
    uv run python scripts/eval_rag.py --mode dense --mode hybrid --no-mlflow

Every mode runs twice, with abstention thresholds on and off. The acceptance
gate reads the thresholds-on `hybrid_rerank` suite, because that is the tool as
shipped; the thresholds-off suites exist so the ablation compares ranking
without each mode's threshold tightness confounding it (day 10 measured
`dense`'s cut just under its worst covered question and `hybrid_rerank`'s far
under its own, so one run per mode could not tell the two apart).

No LLM call anywhere - both models are local, so this is free and can be
re-run as often as a change needs it. The cost that does matter in CI is wall
clock: `hybrid_rerank` runs each query through a ~600 MB cross-encoder on CPU
(day 10: 14.2 s/query average). --max-questions and --max-refusals exist for
day 20's fast CI gate, which needs this job to finish in a couple of minutes
rather than the ~14 minutes a full 65-query, 2-threshold, 3-mode sweep takes.
The gate itself only reads recall over `gold.questions` and trap rejection
over `gold.traps` (4, always run in full - they are cheap and the whole
point); refusals are scored but never gate, so trimming them costs nothing.
"""

from __future__ import annotations

import argparse
import dataclasses
from pathlib import Path

from football_ai.console import force_utf8
from football_ai.data.db import REPO_ROOT, connect, readonly_dsn
from football_ai.evals.rag.goldset import load as load_gold
from football_ai.evals.rag.report import score, to_json, to_markdown, trap_rejection
from football_ai.evals.rag.runner import run_mode
from football_ai.evals.rag.tracking import log_suite
from football_ai.rag.config import VALID_MODES
from football_ai.rag.config import load as load_config
from football_ai.rag.embeddings import Embedder
from football_ai.rag.rerank import Reranker

RECALL_THRESHOLD = 0.85
TRAP_THRESHOLD = 0.80
GATE_MODE = "hybrid_rerank"

_DEFAULT_MODES = ("dense", "hybrid", "hybrid_rerank")
_REPORT_DIR = REPO_ROOT / "reports"


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        action="append",
        choices=sorted(VALID_MODES),
        help="repeatable; defaults to all three",
    )
    parser.add_argument("--no-mlflow", action="store_true")
    parser.add_argument("--json", type=Path, default=_REPORT_DIR / "rag_eval.json")
    parser.add_argument("--markdown", type=Path, default=_REPORT_DIR / "rag_eval.md")
    parser.add_argument(
        "--max-questions",
        type=int,
        default=None,
        metavar="N",
        help="score only the first N of gold.questions (day 20's CI gate)",
    )
    parser.add_argument(
        "--max-refusals",
        type=int,
        default=None,
        metavar="N",
        help="run only the first N refusals; they never gate, so 0 is a valid time-saver",
    )
    parser.add_argument(
        "--on-only",
        action="store_true",
        help="skip the thresholds-off pass; halves run time when the ablation isn't needed",
    )
    return parser.parse_args()


def main() -> None:
    force_utf8()
    args = _parse_args()
    modes = tuple(args.mode) if args.mode else _DEFAULT_MODES
    threshold_settings = (True,) if args.on_only else (True, False)

    cfg = load_config()
    gold = load_gold()
    if args.max_questions is not None:
        gold = dataclasses.replace(gold, questions=gold.questions[: args.max_questions])
    if args.max_refusals is not None:
        gold = dataclasses.replace(gold, refusals=gold.refusals[: args.max_refusals])
    embedder = Embedder()
    # Only built when a reranking mode is actually requested: the other two
    # must not pay for a ~600 MB download they never use.
    reranker = Reranker(model_name=cfg.rerank_model) if GATE_MODE in modes else None

    conn = connect(readonly_dsn())
    suites = []
    try:
        for mode in modes:
            for thresholds_enabled in threshold_settings:
                setting = "on" if thresholds_enabled else "off"
                print(f"running {mode} (thresholds {setting}) ...", flush=True)
                suite = run_mode(
                    conn,
                    gold,
                    mode=mode,
                    embed_fn=embedder.embed,
                    rerank_fn=reranker.score if reranker is not None else None,
                    config=cfg,
                    thresholds_enabled=thresholds_enabled,
                )
                suites.append(suite)
                scores = score(suite.results)
                rejected, total = trap_rejection(suite)
                print(
                    f"  recall@5 {scores.recall:.1%}  MRR {scores.mrr:.3f}  "
                    f"precision {scores.context_precision:.1%}  "
                    f"traps {rejected}/{total}  {suite.seconds:.0f}s",
                    flush=True,
                )
                if not args.no_mlflow:
                    log_suite(suite, run_name=f"{mode}-thresholds-{setting}")
    finally:
        conn.close()

    markdown = to_markdown(suites, recall_threshold=RECALL_THRESHOLD, trap_threshold=TRAP_THRESHOLD)
    args.json.parent.mkdir(parents=True, exist_ok=True)
    args.json.write_text(to_json(suites), encoding="utf-8")
    args.markdown.write_text(markdown, encoding="utf-8")
    print(f"\nwrote {args.markdown} and {args.json}")

    gate = next((s for s in suites if s.mode == GATE_MODE and s.thresholds_enabled), None)
    if gate is None:
        print(f"\n{GATE_MODE} not run; acceptance gate not evaluated")
        return

    recall = score(gate.results).recall
    rejected, total = trap_rejection(gate)
    rejection = rejected / total if total else 0.0
    print(
        f"\ngate ({GATE_MODE}, thresholds on): recall@5 {recall:.1%} "
        f"(threshold {RECALL_THRESHOLD:.0%}), trap rejection {rejected}/{total} "
        f"(threshold {TRAP_THRESHOLD:.0%})"
    )
    if recall < RECALL_THRESHOLD or rejection < TRAP_THRESHOLD:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
