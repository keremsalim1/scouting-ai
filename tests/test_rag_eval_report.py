"""Aggregation and rendering of suite results."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from football_ai.evals.rag.goldset import GoldChunk
from football_ai.evals.rag.report import (
    abstention_cost,
    by_category,
    cited_refusal,
    from_json,
    latency,
    mode_agreement,
    refusal_abstentions,
    score,
    to_json,
    to_markdown,
    trap_rejection,
    trap_rejection_by_kind,
)
from football_ai.evals.rag.runner import (
    QuestionResult,
    RefusalResult,
    SuiteResult,
    TrapResult,
)
from football_ai.rag.config import load as load_config


def _r(
    id: str = "q1",
    recall: float = 1.0,
    mrr: float = 1.0,
    cp: float = 1.0,
    seconds: float = 0.5,
    category: str = "plain",
    abstained: bool = False,
) -> QuestionResult:
    return QuestionResult(
        id=id,
        category=category,
        question="soru",
        mode="dense",
        returned=(GoldChunk("shooting", 0),),
        abstained=abstained,
        recall=recall,
        mrr=mrr,
        context_precision=cp,
        seconds=seconds,
    )


def _t(
    id: str = "trap-1",
    kind: str = "missing_data",
    abstained: bool = True,
    seconds: float = 0.5,
) -> TrapResult:
    return TrapResult(
        id=id,
        kind=kind,
        question="tuzak",
        mode="dense",
        abstained=abstained,
        relevance_score=0.01,
        seconds=seconds,
    )


def _f(
    id: str = "refusal-1",
    abstained: bool = False,
    recall: float = 1.0,
    seconds: float = 0.5,
) -> RefusalResult:
    return RefusalResult(
        id=id,
        question="2024/25 verisi var mı?",
        mode="dense",
        returned=(GoldChunk("scope-and-limitations", 0),),
        abstained=abstained,
        recall=recall,
        mrr=recall,
        seconds=seconds,
    )


def _suite(
    mode: str = "dense",
    thresholds_enabled: bool = True,
    results: list[QuestionResult] | None = None,
    traps: list[TrapResult] | None = None,
    refusals: list[RefusalResult] | None = None,
    **_overrides: Any,
) -> SuiteResult:
    return SuiteResult(
        mode=mode,
        thresholds_enabled=thresholds_enabled,
        started_at=datetime.now(UTC),
        config=load_config(),
        results=tuple(results if results is not None else [_r()]),
        traps=tuple(traps if traps is not None else [_t()]),
        refusals=tuple(refusals if refusals is not None else [_f()]),
        seconds=1.0,
    )


def test_cited_refusal_needs_both_an_answer_and_the_source():
    """Three ways to get this question wrong, two of which look fine.

    Abstaining scores 0 because the corpus holds the answer; answering
    without the gold chunk scores 0 because the claim would be uncited. Only
    answered-and-sourced counts.
    """
    suite = _suite(
        refusals=[
            _f(id="a", abstained=False, recall=1.0),
            _f(id="b", abstained=True, recall=0.0),
            _f(id="c", abstained=False, recall=0.0),
        ]
    )
    assert cited_refusal(suite) == (1, 3)
    assert refusal_abstentions(suite) == (1, 3)


def test_an_abstention_is_never_cited_even_with_recall():
    # Belt and braces: a scorer that only looked at recall would call a
    # silenced question correct if the gold chunk happened to be in `returned`.
    suite = _suite(refusals=[_f(abstained=True, recall=1.0)])
    assert cited_refusal(suite) == (0, 1)


def test_latency_includes_refusal_queries():
    suite = _suite(
        results=[_r(seconds=1.0)],
        traps=[_t(seconds=1.0)],
        refusals=[_f(seconds=9.0)],
    )
    median, p95 = latency(suite)
    assert (median, p95) == (1.0, 9.0)


def test_a_suite_without_refusals_reports_na_not_zero_percent():
    # Pre-D-037 runs have no refusal suite. Rendering 0% would read as total
    # failure of a measurement that was never taken.
    suite = _suite(refusals=[])
    assert cited_refusal(suite) == (0, 0)
    markdown = to_markdown([suite], recall_threshold=0.85, trap_threshold=0.8)
    assert "| cited refusal | n/a |" in markdown


def test_refusals_survive_the_json_round_trip():
    suite = _suite(refusals=[_f(id="refusal-07", abstained=False, recall=1.0)])
    restored = from_json(to_json([suite]))[0]
    assert restored.refusals[0].id == "refusal-07"
    assert restored.refusals[0].cited is True
    assert restored.refusals[0].returned == (GoldChunk("scope-and-limitations", 0),)


def test_old_reports_without_refusals_still_load():
    import json

    payload = json.loads(to_json([_suite()]))
    del payload[0]["refusals"]
    restored = from_json(json.dumps(payload))[0]
    assert restored.refusals == ()


def test_score_averages_the_three_metrics_and_counts():
    scores = score([_r(recall=1.0, mrr=1.0, cp=0.5), _r(recall=0.0, mrr=0.0, cp=0.0)])
    assert scores.n == 2
    assert scores.recall == pytest.approx(0.5)
    assert scores.context_precision == pytest.approx(0.25)


def test_score_of_no_results_is_zero_not_a_crash():
    scores = score([])
    assert (scores.n, scores.recall) == (0, 0.0)


def test_by_category_scores_each_shape_separately():
    suite = _suite(
        results=[
            _r(id="a", category="identifier", recall=1.0),
            _r(id="b", category="identifier", recall=0.0),
            _r(id="c", category="plain", recall=1.0),
        ]
    )
    per_shape = by_category(suite)
    assert per_shape["identifier"].recall == pytest.approx(0.5)
    assert per_shape["plain"].recall == 1.0


def test_trap_rejection_counts_abstentions():
    suite = _suite(
        traps=[
            _t(id="t1", abstained=True),
            _t(id="t2", abstained=True),
            _t(id="t3", abstained=False),
        ]
    )
    assert trap_rejection(suite) == (2, 3)


def test_trap_rejection_by_kind_names_the_failing_kind():
    # "refuses other sports but not missing-data questions" is actionable;
    # one pooled percentage is not
    suite = _suite(
        traps=[
            _t(id="t1", kind="missing_data", abstained=False),
            _t(id="t2", kind="out_of_scope", abstained=True),
        ]
    )
    assert trap_rejection_by_kind(suite) == {
        "missing_data": (0, 1),
        "out_of_scope": (1, 1),
    }


def test_latency_reports_median_and_p95_not_mean():
    suite = _suite(
        results=[_r(id=f"q{i}", seconds=s) for i, s in enumerate([1.0, 1.0, 1.0, 1.0, 30.0])]
    )
    median, p95 = latency(suite)
    assert median == pytest.approx(1.0)
    assert p95 > median


def test_latency_includes_trap_queries():
    # traps are queries too; excluding them would understate the cost of a run
    suite = _suite(
        results=[_r(seconds=1.0)],
        traps=[_t(seconds=9.0)],
        refusals=[],
    )
    median, _ = latency(suite)
    assert median == pytest.approx(5.0)


def test_mode_agreement_lists_questions_the_modes_disagree_on():
    a = _suite(mode="dense", results=[_r(id="q1", recall=1.0), _r(id="q2", recall=0.0)])
    b = _suite(mode="hybrid", results=[_r(id="q1", recall=1.0), _r(id="q2", recall=1.0)])
    assert [row[0] for row in mode_agreement([a, b])] == ["q2"]


def test_mode_agreement_compares_only_within_one_threshold_setting():
    # a thresholds-off suite is a different experiment; pairing it with a
    # thresholds-on one would report an abstention effect as a ranking
    # disagreement
    on = _suite(mode="dense", thresholds_enabled=True, results=[_r(id="q1", recall=0.0)])
    off = _suite(mode="dense", thresholds_enabled=False, results=[_r(id="q1", recall=1.0)])
    assert mode_agreement([on, off]) == ()


def test_abstention_cost_is_the_recall_difference_between_the_paired_runs():
    # this is what the two runs buy: a number for false abstention
    on = _suite(
        mode="dense",
        thresholds_enabled=True,
        results=[_r(id="q1", recall=0.0), _r(id="q2", recall=1.0)],
    )
    off = _suite(
        mode="dense",
        thresholds_enabled=False,
        results=[_r(id="q1", recall=1.0), _r(id="q2", recall=1.0)],
    )
    assert abstention_cost(on, off) == pytest.approx(0.5)


def test_abstention_cost_refuses_a_mismatched_pair():
    # the module's contract is that a number never gets mislabelled; pairing
    # dense-on with rerank-off would produce a plausible meaningless figure
    on = _suite(mode="dense", thresholds_enabled=True)
    off = _suite(mode="hybrid_rerank", thresholds_enabled=False)
    with pytest.raises(ValueError, match="mode"):
        abstention_cost(on, off)


def test_abstention_cost_refuses_two_runs_of_the_same_setting():
    on = _suite(mode="dense", thresholds_enabled=True)
    with pytest.raises(ValueError, match="thresholds"):
        abstention_cost(on, on)


def test_markdown_reports_counts_next_to_percentages():
    # 50 questions means one question is two points; a bare percentage invites
    # reading noise as a result
    text = to_markdown(
        [_suite(results=[_r(recall=1.0)])], recall_threshold=0.85, trap_threshold=0.80
    )
    assert "1/1" in text


def test_markdown_separates_the_two_threshold_settings():
    on = _suite(mode="dense", thresholds_enabled=True)
    off = _suite(mode="dense", thresholds_enabled=False)
    text = to_markdown([on, off], recall_threshold=0.85, trap_threshold=0.80)
    assert "thresholds on" in text
    assert "thresholds off" in text


def test_json_round_trips_a_suite():
    suites = [_suite(results=[_r(id="q1")], traps=[_t(kind="unclaimed")])]
    restored = from_json(to_json(suites))
    assert restored[0].results[0].id == "q1"
    assert restored[0].traps[0].kind == "unclaimed"
    assert restored[0].thresholds_enabled is True
    assert restored[0].config.rrf_k == load_config().rrf_k
