"""Aggregate suite results and render them.

Three things this module refuses to do, each because it would mislead:

  * Report a percentage without its count. Fifty questions means one question
    is two percentage points, so a pooled difference under roughly five points
    between modes is noise. `n` travels with every score.
  * Compare a thresholds-on suite against a thresholds-off one as if they were
    two modes. They are two experiments; mixing them reports an abstention
    effect as a ranking disagreement.
  * Average latency. Day 10 measured identical code at 26.6 s and 14.2 s
    depending on model warm state, so the mean is the one statistic guaranteed
    to mislead. Median and p95 instead.

Follows evals/sql/report.py for the JSON payload shape and the markdown
section builder.
"""

from __future__ import annotations

import dataclasses
import json
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from football_ai.evals.rag.goldset import SHAPES, TRAP_KINDS, GoldChunk
from football_ai.evals.rag.runner import (
    QuestionResult,
    RefusalResult,
    SuiteResult,
    TrapResult,
)
from football_ai.rag.config import RagConfig


@dataclass(frozen=True)
class Scores:
    n: int
    recall: float
    mrr: float
    context_precision: float


def score(results: Sequence[QuestionResult]) -> Scores:
    if not results:
        return Scores(n=0, recall=0.0, mrr=0.0, context_precision=0.0)
    count = len(results)
    return Scores(
        n=count,
        recall=sum(r.recall for r in results) / count,
        mrr=sum(r.mrr for r in results) / count,
        context_precision=sum(r.context_precision for r in results) / count,
    )


def by_category(suite: SuiteResult) -> dict[str, Scores]:
    grouped: dict[str, list[QuestionResult]] = {}
    for result in suite.results:
        grouped.setdefault(result.category, []).append(result)
    return {category: score(items) for category, items in grouped.items()}


def trap_rejection(suite: SuiteResult) -> tuple[int, int]:
    return sum(1 for t in suite.traps if t.abstained), len(suite.traps)


def trap_rejection_by_kind(suite: SuiteResult) -> dict[str, tuple[int, int]]:
    grouped: dict[str, list[TrapResult]] = {}
    for trap in suite.traps:
        grouped.setdefault(trap.kind, []).append(trap)
    return {
        kind: (sum(1 for t in traps if t.abstained), len(traps)) for kind, traps in grouped.items()
    }


def cited_refusal(suite: SuiteResult) -> tuple[int, int]:
    """How many "that does not exist" questions were answered *with a source*.

    Reported separately from trap rejection because the two measure opposite
    correct behaviours. Day 12 (D-037) split them when the scope note turned
    nine traps into answerable questions: silence on a refusal question is now
    a failure, and a single rejection rate would have scored the corpus
    getting better as the system getting worse.
    """
    return sum(1 for r in suite.refusals if r.cited), len(suite.refusals)


def refusal_abstentions(suite: SuiteResult) -> tuple[int, int]:
    """False silences: the corpus answers these, the threshold hid it."""
    return sum(1 for r in suite.refusals if r.abstained), len(suite.refusals)


def latency(suite: SuiteResult) -> tuple[float, float]:
    """Median and nearest-rank p95 over every query in the suite."""
    samples = sorted(
        [r.seconds for r in suite.results]
        + [t.seconds for t in suite.traps]
        + [r.seconds for r in suite.refusals]
    )
    if not samples:  # pragma: no cover - a suite always has queries
        return 0.0, 0.0
    index = min(len(samples) - 1, round(0.95 * (len(samples) - 1)))
    return statistics.median(samples), samples[index]


def abstention_cost(on: SuiteResult, off: SuiteResult) -> float:
    """Recall lost to abstention: the whole point of running each mode twice.

    Guarded because an unguarded version produces a plausible meaningless
    number: pair `dense` thresholds-on with `hybrid_rerank` thresholds-off and
    you get a difference that reads like an abstention cost but is mostly a
    mode difference. This module's contract is that a number never gets
    mislabelled, and a silent footgun here would break it from the inside.
    """
    if on.mode != off.mode:
        msg = (
            f"abstention_cost needs one mode, got {on.mode!r} and {off.mode!r}; "
            "the difference would be a mode comparison wearing an abstention "
            "label"
        )
        raise ValueError(msg)
    if on.thresholds_enabled == off.thresholds_enabled:
        msg = (
            "abstention_cost needs one thresholds-on and one thresholds-off "
            f"suite, got thresholds_enabled={on.thresholds_enabled} twice"
        )
        raise ValueError(msg)
    return score(off.results).recall - score(on.results).recall


def mode_agreement(suites: Sequence[SuiteResult]) -> tuple[tuple, ...]:
    """Per-question rows where the modes disagree, within one threshold setting.

    Day 6's disagreement table is where the real learning came from; a pooled
    average cannot tell you *which* question each mode fails.
    """
    rows: list[tuple] = []
    for enabled in (True, False):
        group = [s for s in suites if s.thresholds_enabled is enabled]
        if len(group) < 2:
            continue
        ids = [r.id for r in group[0].results]
        for question_id in ids:
            recalls = []
            for suite in group:
                match = next((r for r in suite.results if r.id == question_id), None)
                recalls.append(None if match is None else match.recall)
            if len({r for r in recalls if r is not None}) > 1:
                rows.append((question_id, enabled, *recalls))
    return tuple(rows)


def _chunk_payload(chunk: GoldChunk) -> dict:
    return {"doc_id": chunk.doc_id, "chunk_index": chunk.chunk_index}


def _result_payload(result: QuestionResult) -> dict:
    payload = dataclasses.asdict(result)
    payload["returned"] = [_chunk_payload(c) for c in result.returned]
    return payload


def _refusal_payload(result: RefusalResult) -> dict:
    payload = dataclasses.asdict(result)
    payload["returned"] = [_chunk_payload(c) for c in result.returned]
    # `cited` is a property, so asdict drops it. Written out because the
    # headline number of this suite must be readable from the JSON without
    # re-deriving it.
    payload["cited"] = result.cited
    return payload


def to_json(suites: Sequence[SuiteResult]) -> str:
    payload = [
        {
            "mode": suite.mode,
            "thresholds_enabled": suite.thresholds_enabled,
            "started_at": suite.started_at.isoformat(),
            "config": dataclasses.asdict(suite.config),
            "results": [_result_payload(r) for r in suite.results],
            "traps": [dataclasses.asdict(t) for t in suite.traps],
            "refusals": [_refusal_payload(r) for r in suite.refusals],
            "seconds": suite.seconds,
        }
        for suite in suites
    ]
    return json.dumps(payload, ensure_ascii=False, indent=2)


def from_json(text: str) -> tuple[SuiteResult, ...]:
    suites = []
    for raw in json.loads(text):
        results = tuple(
            QuestionResult(
                **{
                    **r,
                    "returned": tuple(GoldChunk(**chunk) for chunk in r["returned"]),
                }
            )
            for r in raw["results"]
        )
        suites.append(
            SuiteResult(
                mode=raw["mode"],
                thresholds_enabled=raw["thresholds_enabled"],
                started_at=datetime.fromisoformat(raw["started_at"]),
                config=RagConfig(**raw["config"]),
                results=results,
                traps=tuple(TrapResult(**t) for t in raw["traps"]),
                refusals=tuple(
                    RefusalResult(
                        **{
                            **{k: v for k, v in r.items() if k != "cited"},
                            "returned": tuple(GoldChunk(**chunk) for chunk in r["returned"]),
                        }
                    )
                    # Older reports (before D-037) have no refusals key.
                    for r in raw.get("refusals", [])
                ),
                seconds=raw["seconds"],
            )
        )
    return tuple(suites)


def _pct(value: float) -> str:
    return f"{value * 100:.1f}%"


def _suite_section(
    suite: SuiteResult, *, recall_threshold: float, trap_threshold: float
) -> list[str]:
    scores = score(suite.results)
    rejected, total = trap_rejection(suite)
    cited, refusal_total = cited_refusal(suite)
    silenced, _ = refusal_abstentions(suite)
    median, p95 = latency(suite)
    setting = "thresholds on" if suite.thresholds_enabled else "thresholds off"

    lines = [
        f"### `{suite.mode}` — {setting}",
        "",
        "| metric | value | count |",
        "| --- | --- | --- |",
        f"| recall@5 | {_pct(scores.recall)} | {round(scores.recall * scores.n)}/{scores.n} |",
        f"| MRR@5 | {scores.mrr:.3f} | {scores.n} |",
        f"| context precision@5 | {_pct(scores.context_precision)} | {scores.n} |",
        f"| trap rejection | {_pct(rejected / total) if total else 'n/a'} | {rejected}/{total} |",
        f"| cited refusal | {_pct(cited / refusal_total) if refusal_total else 'n/a'} "
        f"| {cited}/{refusal_total} |",
        f"| false silence on refusals | {silenced}/{refusal_total} | — |",
        f"| latency median / p95 | {median:.2f} s / {p95:.2f} s "
        f"| {scores.n + total + refusal_total} queries |",
        "",
    ]

    if suite.thresholds_enabled:
        recall_verdict = "PASS" if scores.recall >= recall_threshold else "FAIL"
        trap_verdict = "PASS" if total and rejected / total >= trap_threshold else "FAIL"
        lines += [
            f"Acceptance: recall@5 {recall_verdict} (threshold "
            f"{_pct(recall_threshold)}), trap rejection {trap_verdict} "
            f"(threshold {_pct(trap_threshold)}).",
            "",
        ]
        if refusal_total:
            lines += [
                f"Cited refusal is reported, not gated: the suite was created on "
                f"day 12 and has no prior measurement to set a threshold "
                f"against. With n={refusal_total} one question is "
                f"{100 / refusal_total:.0f} points.",
                "",
            ]

    per_shape = by_category(suite)
    lines += ["| shape | recall@5 | MRR@5 | precision@5 | n |", "| --- | --- | --- | --- | --- |"]
    for shape in SHAPES:
        shape_scores = per_shape.get(shape)
        if shape_scores is None:
            continue
        lines.append(
            f"| {shape} | {_pct(shape_scores.recall)} "
            f"({round(shape_scores.recall * shape_scores.n)}/{shape_scores.n}) | "
            f"{shape_scores.mrr:.3f} | {_pct(shape_scores.context_precision)} | "
            f"{shape_scores.n} |"
        )
    lines.append("")

    by_kind = trap_rejection_by_kind(suite)
    lines += ["| trap kind | rejected |", "| --- | --- |"]
    for kind in TRAP_KINDS:
        counts = by_kind.get(kind)
        if counts is None:
            continue
        lines.append(f"| {kind} | {counts[0]}/{counts[1]} |")
    lines.append("")
    return lines


def to_markdown(
    suites: Sequence[SuiteResult], *, recall_threshold: float, trap_threshold: float
) -> str:
    lines = [
        "# RAG retrieval evaluation",
        "",
        "Three suites, three correct behaviours. **Answerable questions** (five "
        "query shapes) are scored on recall / MRR / precision. **Cited refusals** "
        'are questions whose answer is "that does not exist here"; the right '
        "outcome is an answer *with* the passage that says so, and silence is a "
        "failure. **Traps** are questions the corpus neither documents nor "
        "denies, where silence is the only honest answer. Both of the latter "
        "stay out of the recall denominator.",
        "",
        "The refusal suite exists because day 12's `kb/scope-and-limitations.md` "
        "turned nine of day 11's twelve traps into answerable questions — the "
        "trap set was by construction a set of questions about the corpus's "
        "boundaries, so documenting the boundaries answered them (D-037). "
        "Collapsing the two would score that improvement as a regression.",
        "",
        "**One question is two percentage points.** A pooled difference under "
        "roughly five points between modes is noise, and a per-shape number "
        "(n=10) moves ten points per question. Counts are printed beside every "
        "percentage for that reason.",
        "",
        "Recall@5 over a ~50-chunk corpus is an easy test — five passages are a "
        "tenth of the corpus. These numbers are a regression net under "
        "`methodology_search`, not proof of retrieval quality.",
        "",
    ]

    for suite in suites:
        lines += _suite_section(
            suite, recall_threshold=recall_threshold, trap_threshold=trap_threshold
        )

    paired = [
        (on, off)
        for on in suites
        if on.thresholds_enabled
        for off in suites
        if not off.thresholds_enabled and off.mode == on.mode
    ]
    if paired:
        lines += [
            "## What abstention costs",
            "",
            "The recall difference between the paired runs. This is why each "
            "mode runs twice: each mode's threshold sits at a different "
            "tightness relative to its own score distribution, so a "
            "single-run ablation cannot tell *ranks better* from "
            "*abstains less*.",
            "",
            "| mode | recall (thresholds on) | recall (off) | cost |",
            "| --- | --- | --- | --- |",
        ]
        for on, off in paired:
            lines.append(
                f"| {on.mode} | {_pct(score(on.results).recall)} | "
                f"{_pct(score(off.results).recall)} | "
                f"{_pct(abstention_cost(on, off))} |"
            )
        lines.append("")

    rows = mode_agreement(suites)
    if rows:
        modes = [s.mode for s in suites if s.thresholds_enabled]
        lines += [
            "## Where the modes disagree",
            "",
            "Per-question recall, for the questions the modes do not agree on. "
            "Day 6's disagreement table is where the real learning came from.",
            "",
            "| question | thresholds | " + " | ".join(modes) + " |",
            "| --- | --- | " + " | ".join("---" for _ in modes) + " |",
        ]
        for row in rows:
            question_id, enabled, *recalls = row
            setting = "on" if enabled else "off"
            cells = " | ".join("—" if r is None else f"{r:.0f}" for r in recalls)
            lines.append(f"| {question_id} | {setting} | {cells} |")
        lines.append("")

    return "\n".join(lines)
