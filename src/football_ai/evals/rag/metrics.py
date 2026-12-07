"""Retrieval metrics over a ranked list of chunks.

Pure functions, no database and no models, so the definitions can be pinned
by unit tests. That matters more than it sounds: each of these has two
defensible definitions, and picking silently would mean two runs computing
different numbers under the same label.

The definitions this project uses, and why:

  * `recall_at_k` answers "did the tool surface an answer", so any gold chunk
    in the top k counts - except on a `requires_all` question, where the
    question genuinely needs both notes and a half-answer is a miss.
  * `mrr_at_k` scores 0 on a miss rather than being dropped. Recall saturates
    on a 50-chunk corpus; MRR is what separates rank 1 from rank 5, and
    excluding misses from the mean would flatter exactly the runs that fail.
  * `context_precision_at_k` divides by `min(k, len(gold))`, not by `k`. A
    question with two gold chunks cannot exceed 2/5 raw, so a pooled raw
    average would be governed by how many gold chunks each question happens
    to have rather than by retrieval quality - arithmetic reading as failure.

All three compare chunks, not documents. `metric-glossary.md` alone is eight
chunks, and accepting any of them for a label pointing at one would quietly
loosen every number here.
"""

from __future__ import annotations

from collections.abc import Sequence

from football_ai.evals.rag.goldset import GoldChunk, Question, Refusal

# Both suites carry `gold` and `requires_all`, so one set of functions scores
# them. Spelled as a union rather than a Protocol because there are exactly
# two labelled types and a reader should be able to see which.
Labelled = Question | Refusal


def _found(returned: Sequence[GoldChunk], question: Labelled, k: int) -> set[GoldChunk]:
    """The distinct gold chunks present in the top k."""
    return set(returned[:k]) & set(question.gold)


def recall_at_k(returned: Sequence[GoldChunk], question: Labelled, k: int) -> float:
    found = _found(returned, question, k)
    if question.requires_all:
        return 1.0 if len(found) == len(set(question.gold)) else 0.0
    return 1.0 if found else 0.0


def mrr_at_k(returned: Sequence[GoldChunk], question: Labelled, k: int) -> float:
    gold = set(question.gold)
    for rank, chunk in enumerate(returned[:k], start=1):
        if chunk in gold:
            return 1.0 / rank
    return 0.0


def context_precision_at_k(returned: Sequence[GoldChunk], question: Labelled, k: int) -> float:
    achievable = min(k, len(set(question.gold)))
    if achievable == 0:  # pragma: no cover - goldset.parse rejects empty gold
        return 0.0
    return len(_found(returned, question, k)) / achievable
