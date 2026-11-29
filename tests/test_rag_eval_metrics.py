"""The four retrieval metrics, over synthetic rankings.

Each ambiguous definition from the spec is pinned by a named test here rather
than by prose, because the failure mode is two runs computing different
numbers under the same label.
"""

from __future__ import annotations

import pytest

from football_ai.evals.rag.goldset import GoldChunk, Question
from football_ai.evals.rag.metrics import (
    context_precision_at_k,
    mrr_at_k,
    recall_at_k,
)


def _c(doc_id: str, index: int) -> GoldChunk:
    return GoldChunk(doc_id=doc_id, chunk_index=index)


def _question(
    gold: list[tuple[str, int]], requires_all: bool = False, category: str = "plain"
) -> Question:
    return Question(
        id="q",
        question="soru",
        category=category,
        gold=tuple(_c(doc_id, index) for doc_id, index in gold),
        requires_all=requires_all,
        notes="",
    )


def test_recall_is_one_when_any_gold_chunk_is_in_top_k():
    q = _question(gold=[("a", 0), ("b", 1)], requires_all=False)
    assert recall_at_k([_c("x", 0), _c("b", 1)], q, k=5) == 1.0


def test_recall_is_zero_when_no_gold_chunk_is_in_top_k():
    q = _question(gold=[("a", 0)], requires_all=False)
    assert recall_at_k([_c("x", 0)], q, k=5) == 0.0


def test_recall_requires_every_gold_chunk_when_requires_all():
    # a multi_doc question is not half-answered: one of two is a miss
    q = _question(gold=[("a", 0), ("b", 1)], requires_all=True)
    assert recall_at_k([_c("a", 0), _c("z", 9)], q, k=5) == 0.0
    assert recall_at_k([_c("a", 0), _c("b", 1)], q, k=5) == 1.0


def test_recall_ignores_gold_chunks_below_k():
    q = _question(gold=[("a", 0)], requires_all=False)
    ranking = [_c("x", i) for i in range(5)] + [_c("a", 0)]
    assert recall_at_k(ranking, q, k=5) == 0.0


def test_recall_of_an_empty_result_is_zero():
    # an abstained answerable question: scored, not crashed, not skipped
    assert recall_at_k([], _question(gold=[("a", 0)]), k=5) == 0.0


def test_recall_distinguishes_chunks_of_the_same_document():
    # labels are chunk-level, not topic-level: metric-glossary alone is 8
    # chunks, and accepting any of them would quietly loosen the metric
    q = _question(gold=[("metric-glossary", 2)])
    assert recall_at_k([_c("metric-glossary", 5)], q, k=5) == 0.0
    assert recall_at_k([_c("metric-glossary", 2)], q, k=5) == 1.0


def test_mrr_is_the_reciprocal_rank_of_the_first_gold_chunk():
    q = _question(gold=[("b", 0)])
    assert mrr_at_k([_c("x", 0), _c("b", 0)], q, k=5) == pytest.approx(0.5)


def test_mrr_uses_the_first_gold_chunk_when_several_match():
    q = _question(gold=[("a", 0), ("b", 0)])
    assert mrr_at_k([_c("x", 0), _c("b", 0), _c("a", 0)], q, k=5) == pytest.approx(0.5)


def test_mrr_is_zero_on_a_miss():
    # zero, not dropped: excluding misses would inflate the mean
    assert mrr_at_k([_c("x", 0)], _question(gold=[("a", 0)]), k=5) == 0.0


def test_context_precision_is_normalised_by_what_is_achievable():
    # two gold chunks cannot exceed 2/5 raw, so a pooled average of the raw
    # ratio would be governed by how many gold chunks each question happens to
    # have rather than by retrieval quality
    q = _question(gold=[("a", 0), ("b", 0)])
    full = [_c("a", 0), _c("b", 0)] + [_c("x", i) for i in range(3)]
    assert context_precision_at_k(full, q, k=5) == 1.0
    half = [_c("a", 0)] + [_c("x", i) for i in range(4)]
    assert context_precision_at_k(half, q, k=5) == pytest.approx(0.5)


def test_context_precision_of_an_empty_result_is_zero():
    assert context_precision_at_k([], _question(gold=[("a", 0)]), k=5) == 0.0


def test_context_precision_counts_a_duplicate_chunk_once():
    q = _question(gold=[("a", 0)])
    assert context_precision_at_k([_c("a", 0), _c("a", 0)], q, k=5) == 1.0


def test_context_precision_denominator_caps_at_k():
    # more gold chunks than top_n: the achievable maximum is k, not len(gold)
    q = _question(gold=[("a", i) for i in range(8)])
    returned = [_c("a", i) for i in range(5)]
    assert context_precision_at_k(returned, q, k=5) == 1.0
