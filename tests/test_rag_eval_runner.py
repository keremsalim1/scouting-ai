"""The ablation runner, with methodology_search faked out.

No database and no models: `fake_search` replaces the tool itself, so these
tests pin the runner's own behaviour - scoring, timing, the warm-up discard,
and what `thresholds_enabled` does to the config it records.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest

from football_ai.evals.rag import runner
from football_ai.evals.rag.goldset import GoldSet, parse
from football_ai.evals.rag.runner import run_mode
from football_ai.rag.config import RagConfig
from football_ai.rag.config import load as load_config
from football_ai.rag.retrieval import MethodologySearchResult, Passage


def _cfg(**overrides: Any) -> RagConfig:
    return dataclasses.replace(load_config(), **overrides)


def _embed(texts: list[str]) -> np.ndarray:
    return np.zeros((len(texts), 1024), dtype=np.float32)


def _rerank(_query: str, passages: list[str]) -> np.ndarray:
    return np.ones(len(passages), dtype=np.float32)


def _passage(doc_id: str, chunk_index: int) -> Passage:
    return Passage(
        doc_id=doc_id,
        chunk_index=chunk_index,
        topic="shooting",
        source="test",
        title=f"{doc_id} title",
        content="body",
    )


def _answered(refs: list[str]) -> MethodologySearchResult:
    passages = []
    for ref in refs:
        doc_id, index = ref.rsplit(":", 1)
        passages.append(_passage(doc_id, int(index)))
    return MethodologySearchResult(
        query="q",
        mode="dense",
        passages=passages,
        abstained=False,
        relevance_signal="dense_similarity",
        relevance_score=0.9,
        threshold=0.5,
        generated_at=datetime.now(UTC),
    )


def _abstained() -> MethodologySearchResult:
    return MethodologySearchResult(
        query="q",
        mode="dense",
        passages=[],
        abstained=True,
        abstain_reason="yok",
        relevance_signal="dense_similarity",
        relevance_score=0.1,
        threshold=0.5,
        generated_at=datetime.now(UTC),
    )


class _FakeSearch:
    def __init__(self) -> None:
        self.result = _answered(["shooting:0"])
        self.calls = 0
        self.configs: list[RagConfig] = []


@pytest.fixture
def fake_search(monkeypatch: pytest.MonkeyPatch) -> _FakeSearch:
    state = _FakeSearch()

    def methodology_search(_conn, _query, *, config=None, **_kwargs):
        state.calls += 1
        if config is not None:
            state.configs.append(config)
        return state.result

    monkeypatch.setattr(runner, "methodology_search", methodology_search)
    # the corpus guard needs a database; these tests are about the runner
    monkeypatch.setattr(runner, "_corpus_size", lambda _conn: 50)
    return state


@pytest.fixture
def gold() -> GoldSet:
    return parse(
        [
            {
                "id": "q-1",
                "question": "soru",
                "category": "plain",
                "gold": [{"doc_id": "shooting", "chunk_index": 0}],
            }
        ],
        [
            {
                "id": "trap-1",
                "question": "tuzak",
                "kind": "missing_data",
                "why": "yok",
            }
        ],
        [
            {
                "id": "refusal-1",
                "question": "2024/25 verisi var mı?",
                "gold": [{"doc_id": "scope-and-limitations", "chunk_index": 0}],
                "moved_from": "trap-06",
            }
        ],
    )


def test_run_mode_scores_each_question_and_trap(fake_search, gold):
    fake_search.result = _answered(["shooting:0"])
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    assert [r.id for r in suite.results] == ["q-1"]
    assert [t.id for t in suite.traps] == ["trap-1"]
    assert suite.mode == "dense"
    assert suite.results[0].recall == 1.0


def test_an_abstained_answerable_question_scores_zero_without_crashing(fake_search, gold):
    # production thresholds are in force, so a false abstention is a recall
    # miss - it must not raise and must not be dropped from the denominator
    fake_search.result = _abstained()
    suite = run_mode(object(), gold, mode="hybrid_rerank", embed_fn=_embed, rerank_fn=_rerank)
    only = suite.results[0]
    assert only.abstained is True
    assert (only.recall, only.mrr, only.context_precision) == (0.0, 0.0, 0.0)


def test_a_trap_that_returns_passages_is_recorded_as_not_abstained(fake_search, gold):
    fake_search.result = _answered(["shooting:0"])
    suite = run_mode(object(), gold, mode="hybrid_rerank", embed_fn=_embed, rerank_fn=_rerank)
    assert suite.traps[0].abstained is False
    assert suite.traps[0].kind == "missing_data"


def test_a_refusal_question_answered_with_its_source_is_cited(fake_search, gold):
    fake_search.result = _answered(["scope-and-limitations:0"])
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    only = suite.refusals[0]
    assert (only.id, only.abstained, only.recall) == ("refusal-1", False, 1.0)
    assert only.cited is True


def test_a_refusal_records_the_score_the_threshold_judged_it_on(fake_search, gold):
    # When this suite fails it fails on calibration, so the score has to be in
    # the result: day 12's first run omitted it and the separability question
    # had to be re-measured by hand.
    fake_search.result = _answered(["scope-and-limitations:0"])
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    assert suite.refusals[0].relevance_score == pytest.approx(0.9)


def test_a_silenced_refusal_question_is_a_failure_not_a_success(fake_search, gold):
    """The inversion the day 12 split exists for.

    On a trap, silence is correct. On a refusal question the corpus holds the
    answer, so silence is the threshold hiding it - and `cited` has to say so.
    """
    fake_search.result = _abstained()
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    only = suite.refusals[0]
    assert (only.abstained, only.recall, only.cited) == (True, 0.0, False)
    assert suite.traps[0].abstained is True  # same silence, opposite verdict


def test_a_refusal_answered_from_the_wrong_passage_is_not_cited(fake_search, gold):
    # Answering "no such thing" out of a methodology note is an uncited claim:
    # the scope chunk is the only passage that states the absence.
    fake_search.result = _answered(["shooting:0"])
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    assert suite.refusals[0].cited is False


def test_run_mode_records_the_config_it_ran_with(fake_search, gold):
    cfg = _cfg(rrf_k=17)
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed, config=cfg)
    assert suite.config.rrf_k == 17


def test_thresholds_disabled_zeroes_both_thresholds_and_is_recorded(fake_search, gold):
    # the ablation needs ranking isolated from abstention: each mode's
    # threshold sits at a different tightness relative to its own score
    # distribution, so "better recall" would otherwise mean "abstains less"
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed, thresholds_enabled=False)
    assert suite.thresholds_enabled is False
    assert suite.config.dense_abstain_threshold == 0.0
    assert suite.config.rerank_abstain_threshold == 0.0
    # and the zeroed config is what actually reached the tool
    assert fake_search.configs[0].rerank_abstain_threshold == 0.0


def test_thresholds_enabled_leaves_the_configured_values_alone(fake_search, gold):
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed, config=_cfg())
    assert suite.thresholds_enabled is True
    assert suite.config.dense_abstain_threshold == load_config().dense_abstain_threshold


def test_run_mode_discards_a_warm_up_query_before_timing(fake_search, gold):
    # day 10 measured the same code at 26.6s and 14.2s; the difference was
    # model warm state, so the first call must not be in the numbers
    run_mode(object(), gold, mode="dense", embed_fn=_embed)
    expected = len(gold.questions) + len(gold.traps) + len(gold.refusals) + 1
    assert fake_search.calls == expected


def test_run_mode_converts_passages_to_gold_chunks_in_order(fake_search, gold):
    fake_search.result = _answered(["x:1", "shooting:0"])
    suite = run_mode(object(), gold, mode="dense", embed_fn=_embed)
    assert [(c.doc_id, c.chunk_index) for c in suite.results[0].returned] == [
        ("x", 1),
        ("shooting", 0),
    ]
    # rank 2, so MRR is 1/2 - order has to survive the conversion
    assert suite.results[0].mrr == pytest.approx(0.5)


def test_unknown_mode_is_rejected(fake_search, gold):
    with pytest.raises(ValueError, match="mode"):
        run_mode(object(), gold, mode="rerank_only", embed_fn=_embed)
