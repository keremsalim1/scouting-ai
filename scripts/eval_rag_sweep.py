"""Sweep one retrieval parameter at a time and log each point to MLflow.

    make eval-rag-sweep
    make eval-rag-sweep ARGS="--only rerank_candidates"

One factor at a time, not a cross product. The arithmetic decides it: a full
grid over the three dimensions plus the threshold setting is 3x3x3x2 = 54
points, and at 62 queries x ~14 s per reranked query that is about 13.6 hours.
Varying one dimension while the rest stay at the `config/rag.yaml` defaults is
6 points - roughly 25 minutes for the four `hybrid` points and about 50 for the
two reranked ones.

What that costs: interactions stay invisible (a low `rrf_k` paired with deep
candidates, say). If one dimension turns out to matter, a focused
two-dimensional follow-up is cheap and can be run with evidence rather than
speculatively now.

This script never writes to `config/rag.yaml`. It reports; a human edits.
"""

from __future__ import annotations

import argparse
import dataclasses
from collections.abc import Iterator
from dataclasses import dataclass

from football_ai.console import force_utf8
from football_ai.data.db import connect, readonly_dsn
from football_ai.evals.rag.goldset import load as load_gold
from football_ai.evals.rag.report import score, trap_rejection
from football_ai.evals.rag.runner import SuiteResult, run_mode
from football_ai.evals.rag.tracking import log_suite
from football_ai.rag.config import RagConfig
from football_ai.rag.config import load as load_config
from football_ai.rag.embeddings import Embedder
from football_ai.rag.rerank import Reranker


@dataclass(frozen=True)
class Point:
    dimension: str
    value: int
    mode: str


# `rrf_k` does nothing in `dense` (there is no second list to fuse), and
# `rerank_candidates` does nothing outside the reranking mode, so each
# dimension is swept in the mode where it has an effect. Defaults are not
# re-run: `make eval-rag` already measured them.
_GRID: tuple[tuple[str, tuple[int, ...], str], ...] = (
    ("rrf_k", (10, 30), "hybrid"),
    ("candidates", (10, 50), "hybrid"),
    ("rerank_candidates", (10, 50), "hybrid_rerank"),
)


def _points(only: set[str] | None) -> Iterator[Point]:
    for dimension, values, mode in _GRID:
        if only and dimension not in only:
            continue
        for value in values:
            yield Point(dimension=dimension, value=value, mode=mode)


def _config_for(base: RagConfig, point: Point) -> RagConfig:
    if point.dimension == "candidates":
        return dataclasses.replace(
            base, dense_candidates=point.value, lexical_candidates=point.value
        )
    return dataclasses.replace(base, **{point.dimension: point.value})


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--only",
        help="comma-separated dimensions: rrf_k, candidates, rerank_candidates",
    )
    parser.add_argument("--no-mlflow", action="store_true")
    return parser.parse_args()


def _row(point: Point, suite: SuiteResult) -> tuple:
    scores = score(suite.results)
    rejected, total = trap_rejection(suite)
    return (
        f"{point.dimension}={point.value}",
        point.mode,
        scores.recall,
        scores.mrr,
        scores.context_precision,
        f"{rejected}/{total}",
        suite.seconds,
    )


def main() -> None:
    force_utf8()
    args = _parse_args()
    only = {d.strip() for d in args.only.split(",")} if args.only else None

    base = load_config()
    gold = load_gold()
    embedder = Embedder()
    points = list(_points(only))
    needs_reranker = any(p.mode == "hybrid_rerank" for p in points)
    reranker = Reranker(model_name=base.rerank_model) if needs_reranker else None

    conn = connect(readonly_dsn())
    rows: list[tuple] = []
    try:
        for point in points:
            cfg = _config_for(base, point)
            label = f"{point.dimension}={point.value}"
            print(f"running {point.mode} with {label} ...", flush=True)
            suite = run_mode(
                conn,
                gold,
                mode=point.mode,
                embed_fn=embedder.embed,
                rerank_fn=reranker.score if reranker is not None else None,
                config=cfg,
            )
            rows.append(_row(point, suite))
            if not args.no_mlflow:
                log_suite(
                    suite,
                    run_name=f"sweep-{point.mode}-{label}",
                    extra_params={"swept_dimension": point.dimension},
                )
    finally:
        conn.close()

    rows.sort(key=lambda row: -row[2])
    print("\n| point | mode | recall@5 | MRR@5 | precision@5 | traps | seconds |")
    print("| --- | --- | --- | --- | --- | --- | --- |")
    for label, mode, recall, mrr, precision, traps, seconds in rows:
        print(
            f"| {label} | {mode} | {recall:.1%} | {mrr:.3f} | {precision:.1%} | "
            f"{traps} | {seconds:.0f} |"
        )
    print(
        "\nDefaults are not in this table - `make eval-rag` measured them. "
        "Nothing here was written to config/rag.yaml."
    )


if __name__ == "__main__":
    main()
