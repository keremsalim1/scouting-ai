"""Gold set self-validation that needs no database and no model."""

from __future__ import annotations

from typing import Any

from football_ai.evals.rag.goldset import GoldSet, Question, Trap, parse
from football_ai.evals.rag.validate import structural_findings


def _q(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "plain-01",
        "question": "Yüzdelikler ne anlama gelir?",
        "category": "plain",
        "gold": [{"doc_id": "percentile-methodology", "chunk_index": 0}],
        "notes": "n",
    }
    base.update(overrides)
    return base


def _t(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "trap-01",
        "question": "Pres verisi nasıl yorumlanıyor?",
        "kind": "missing_data",
        "why": "yok",
    }
    base.update(overrides)
    return base


def _goldset(questions: list[Question] | None = None, traps: list[Trap] | None = None) -> GoldSet:
    return GoldSet(questions=tuple(questions or ()), traps=tuple(traps or ()))


def _parsed(questions: list[dict] | None = None, traps: list[dict] | None = None):
    return parse(questions or [], traps or [])


def _clean_goldset() -> GoldSet:
    from football_ai.evals.rag.goldset import SHAPES, TRAP_KINDS

    questions = [
        _q(id=f"{shape}-{i:02d}", category=shape, question=f"{shape} {i}")
        for shape in SHAPES
        for i in range(1, 11)
    ]
    traps = [
        _t(id=f"trap-{kind}-{i:02d}", kind=kind, question=f"{kind} {i}")
        for kind in TRAP_KINDS
        for i in range(1, 5)
    ]
    return _parsed(questions, traps)


def test_flags_a_question_reused_from_the_calibration_set():
    # the calibration questions set config/rag.yaml's thresholds; measuring on
    # them is testing on the training set
    gold = _parsed([_q(question="Yüzdelikler nasıl hesaplanıyor?")])
    findings = structural_findings(
        gold, calibration=frozenset({"Yüzdelikler nasıl hesaplanıyor?"}), top_n=5
    )
    assert any("calibration" in f for f in findings)


def test_flags_a_trap_reused_from_the_calibration_set():
    gold = _parsed(traps=[_t(question="Mbappé'nin maaşı ne kadar?")])
    findings = structural_findings(
        gold, calibration=frozenset({"Mbappé'nin maaşı ne kadar?"}), top_n=5
    )
    assert any("calibration" in f for f in findings)


def test_flags_requires_all_with_more_gold_chunks_than_top_n():
    # unsatisfiable by construction: it would depress the score forever
    gold = _parsed(
        [
            _q(
                gold=[{"doc_id": "a", "chunk_index": i} for i in range(6)],
                requires_all=True,
            )
        ]
    )
    findings = structural_findings(gold, calibration=frozenset(), top_n=5)
    assert any("requires_all" in f for f in findings)


def test_flags_requires_all_with_a_single_gold_chunk():
    # requires_all means nothing with one chunk; it signals an authoring slip
    gold = _parsed([_q(requires_all=True)])
    findings = structural_findings(gold, calibration=frozenset(), top_n=5)
    assert any("requires_all" in f for f in findings)


def test_flags_a_question_and_trap_sharing_text():
    gold = _parsed([_q(question="X")], [_t(question="X")])
    assert structural_findings(gold, calibration=frozenset(), top_n=5)


def test_flags_duplicate_question_text_within_the_gold_set():
    gold = _parsed([_q(id="plain-01", question="X"), _q(id="plain-02", question="X")])
    findings = structural_findings(gold, calibration=frozenset(), top_n=5)
    assert any("duplicate" in f for f in findings)


def test_reports_shape_coverage_counts():
    gold = _parsed([_q(id=f"plain-{i:02d}", question=f"q{i}") for i in range(10)])
    findings = structural_findings(gold, calibration=frozenset(), top_n=5)
    # four shapes have zero questions; coverage is reported as a finding
    assert any("identifier" in f for f in findings)


def test_reports_trap_kind_coverage():
    gold = _clean_goldset()
    without_unclaimed = GoldSet(
        questions=gold.questions,
        traps=tuple(t for t in gold.traps if t.kind != "unclaimed"),
    )
    findings = structural_findings(without_unclaimed, calibration=frozenset(), top_n=5)
    assert any("unclaimed" in f for f in findings)


def test_a_clean_set_has_no_findings():
    assert structural_findings(_clean_goldset(), calibration=frozenset(), top_n=5) == []
