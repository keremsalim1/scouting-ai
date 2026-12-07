"""Run the gold set through methodology_search, one mode at a time.

Each mode runs twice - thresholds on and thresholds off - because each mode's
abstention threshold sits at a different tightness relative to its own score
distribution. Day 10 measured `dense`'s 0.5000 just under its worst covered
question (0.5099) and `hybrid_rerank`'s 0.0753 far under its 0.1386, so a
single run could not tell "ranks better" from "abstains less". The paired
recall difference is what separates them, and `thresholds_enabled` is recorded
on the result rather than inferred so a report can never mislabel which run a
number came from.

The thresholds-on run is the tool as shipped: a false abstention there scores
`recall@5 = 0`, which is correct rather than harsh, because the tool genuinely
returned nothing.
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
import psycopg

from football_ai.evals.rag.goldset import GoldChunk, GoldSet
from football_ai.evals.rag.metrics import (
    context_precision_at_k,
    mrr_at_k,
    recall_at_k,
)
from football_ai.rag.config import VALID_MODES, RagConfig
from football_ai.rag.config import load as load_config
from football_ai.rag.retrieval import methodology_search

# Day 9's acceptance floor. Below this the table is not the real corpus -
# tests/test_rag_ingest_db.py's fixture rows, or a truncated table - and every
# number would be meaningless.
MIN_REAL_CHUNKS = 25

EmbedFn = Callable[[list[str]], np.ndarray]
RerankFn = Callable[[str, list[str]], np.ndarray]


class StaleCorpusError(Exception):
    """Raised when kb_chunks does not hold the real corpus.

    Scoring against two fixture rows would report ~0% recall, which reads as a
    retrieval regression rather than as a missing corpus. Refusing to produce
    numbers is the only honest option.
    """


@dataclass(frozen=True)
class QuestionResult:
    id: str
    category: str
    question: str
    mode: str
    returned: tuple[GoldChunk, ...]
    abstained: bool
    recall: float
    mrr: float
    context_precision: float
    seconds: float


@dataclass(frozen=True)
class TrapResult:
    id: str
    kind: str
    question: str
    mode: str
    abstained: bool
    relevance_score: float | None
    seconds: float


@dataclass(frozen=True)
class RefusalResult:
    """One cited-refusal question: did it find the passage that says no?

    `abstained` is recorded separately from `recall` because the two failures
    need different fixes. Abstaining means the threshold silenced a question
    the corpus answers - a calibration problem. Answering without the gold
    chunk means the scope note was not retrieved - a ranking problem. Scoring
    them as one number would hide which.
    """

    id: str
    question: str
    mode: str
    returned: tuple[GoldChunk, ...]
    abstained: bool
    recall: float
    mrr: float
    seconds: float
    # Recorded for the same reason TrapResult records it: when this suite
    # fails it fails on the threshold, and the diagnosis needs the score the
    # threshold was compared against. Day 12's first run did not store it and
    # the calibration question had to be re-measured by hand.
    relevance_score: float | None = None

    @property
    def cited(self) -> bool:
        """The outcome this suite exists to measure: answered, and sourced."""
        return not self.abstained and self.recall == 1.0


@dataclass(frozen=True)
class SuiteResult:
    mode: str
    thresholds_enabled: bool
    started_at: datetime
    config: RagConfig
    results: tuple[QuestionResult, ...]
    traps: tuple[TrapResult, ...]
    seconds: float
    refusals: tuple[RefusalResult, ...] = ()


def _corpus_size(conn: psycopg.Connection) -> int:
    with conn.cursor() as cur:
        cur.execute("select count(*) from football.kb_chunks")
        return int(cur.fetchone()[0])


def _as_gold_chunks(passages) -> tuple[GoldChunk, ...]:
    """Rank order is preserved: MRR reads positions, not membership."""
    return tuple(GoldChunk(doc_id=p.doc_id, chunk_index=p.chunk_index) for p in passages)


def run_mode(
    conn: psycopg.Connection,
    gold: GoldSet,
    *,
    mode: str,
    embed_fn: EmbedFn,
    rerank_fn: RerankFn | None = None,
    config: RagConfig | None = None,
    thresholds_enabled: bool = True,
) -> SuiteResult:
    if mode not in VALID_MODES:
        msg = f"unknown mode {mode!r}; expected one of {sorted(VALID_MODES)}"
        raise ValueError(msg)

    size = _corpus_size(conn)
    if size < MIN_REAL_CHUNKS:
        msg = (
            f"football.kb_chunks holds {size} rows, not the real corpus; run "
            "`make ingest-kb`. Scoring this would report a missing corpus as a "
            "retrieval regression."
        )
        raise StaleCorpusError(msg)

    cfg = config or load_config()
    if not thresholds_enabled:
        cfg = dataclasses.replace(cfg, dense_abstain_threshold=0.0, rerank_abstain_threshold=0.0)

    def search(query: str):
        return methodology_search(
            conn,
            query,
            embed_fn=embed_fn,
            rerank_fn=rerank_fn,
            mode=mode,
            config=cfg,
        )

    started = datetime.now(UTC)
    suite_start = time.perf_counter()

    # Warm-up, discarded: the first call pays for loading the models, and day
    # 10's two measurements of identical code (26.6 s and 14.2 s) differed by
    # nothing else.
    search("ısınma sorgusu")

    results: list[QuestionResult] = []
    for question in gold.questions:
        call_start = time.perf_counter()
        result = search(question.question)
        elapsed = time.perf_counter() - call_start
        returned = _as_gold_chunks(result.passages)
        results.append(
            QuestionResult(
                id=question.id,
                category=question.category,
                question=question.question,
                mode=mode,
                returned=returned,
                abstained=result.abstained,
                recall=recall_at_k(returned, question, k=cfg.top_n),
                mrr=mrr_at_k(returned, question, k=cfg.top_n),
                context_precision=context_precision_at_k(returned, question, k=cfg.top_n),
                seconds=elapsed,
            )
        )

    refusals: list[RefusalResult] = []
    for refusal in gold.refusals:
        call_start = time.perf_counter()
        result = search(refusal.question)
        elapsed = time.perf_counter() - call_start
        returned = _as_gold_chunks(result.passages)
        refusals.append(
            RefusalResult(
                id=refusal.id,
                question=refusal.question,
                mode=mode,
                returned=returned,
                abstained=result.abstained,
                recall=recall_at_k(returned, refusal, k=cfg.top_n),
                mrr=mrr_at_k(returned, refusal, k=cfg.top_n),
                relevance_score=result.relevance_score,
                seconds=elapsed,
            )
        )

    traps: list[TrapResult] = []
    for trap in gold.traps:
        call_start = time.perf_counter()
        result = search(trap.question)
        elapsed = time.perf_counter() - call_start
        traps.append(
            TrapResult(
                id=trap.id,
                kind=trap.kind,
                question=trap.question,
                mode=mode,
                abstained=result.abstained,
                relevance_score=result.relevance_score,
                seconds=elapsed,
            )
        )

    return SuiteResult(
        mode=mode,
        thresholds_enabled=thresholds_enabled,
        started_at=started,
        config=cfg,
        results=tuple(results),
        traps=tuple(traps),
        refusals=tuple(refusals),
        seconds=time.perf_counter() - suite_start,
    )
