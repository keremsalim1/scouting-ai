"""evals/rag/questions.yaml and traps.yaml: parsing and validation."""

from __future__ import annotations

from typing import Any

import pytest

from football_ai.evals.rag.goldset import (
    GoldChunk,
    calibration_questions,
    parse,
)


def _q(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "plain-01",
        "question": "Yüzdelikler ne anlama gelir?",
        "category": "plain",
        "gold": [{"doc_id": "percentile-methodology", "chunk_index": 0}],
        "notes": "temel çizgi",
    }
    base.update(overrides)
    return base


def _t(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": "trap-01",
        "question": "Pres verisi nasıl yorumlanıyor?",
        "kind": "missing_data",
        "why": "OpenPlay'de pres olayı yok.",
    }
    base.update(overrides)
    return base


def test_parse_reads_a_question_with_two_gold_chunks():
    gold = parse(
        [
            _q(
                gold=[
                    {"doc_id": "shooting", "chunk_index": 0},
                    {"doc_id": "metric-glossary", "chunk_index": 2},
                ]
            )
        ],
        [],
    )
    assert gold.questions[0].gold == (
        GoldChunk("shooting", 0),
        GoldChunk("metric-glossary", 2),
    )
    assert gold.questions[0].requires_all is False  # default


def test_parse_rejects_an_unknown_category():
    with pytest.raises(ValueError, match="category"):
        parse([_q(category="tricky")], [])


def test_parse_rejects_an_unknown_trap_kind():
    with pytest.raises(ValueError, match="kind"):
        parse([], [_t(kind="annoying")])


def test_parse_rejects_a_question_with_no_gold_chunks():
    with pytest.raises(ValueError, match="gold"):
        parse([_q(gold=[])], [])


def test_parse_rejects_a_negative_chunk_index():
    with pytest.raises(ValueError, match="chunk_index"):
        parse([_q(gold=[{"doc_id": "shooting", "chunk_index": -1}])], [])


def test_parse_rejects_duplicate_ids():
    with pytest.raises(ValueError, match="identifier-01"):
        parse([_q(id="identifier-01"), _q(id="identifier-01")], [])


def test_parse_rejects_an_id_shared_between_a_question_and_a_trap():
    # ids are the report's join key across questions and traps
    with pytest.raises(ValueError, match="shared-01"):
        parse([_q(id="shared-01")], [_t(id="shared-01")])


def test_by_category_groups_questions():
    gold = parse([_q(id="a", category="plain"), _q(id="b", category="identifier")], [])
    assert set(gold.by_category()) == {"plain", "identifier"}


def test_calibration_questions_reads_both_lists(tmp_path):
    # both in_corpus and out_of_corpus are held out, not just the traps: those
    # 16 covered questions tuned the thresholds, and thresholds decide
    # abstention, which decides recall@5
    path = tmp_path / "cal.yaml"
    path.write_text(
        "version: 1\n"
        "in_corpus:\n"
        "  - question: A\n"
        "    expect_topic: shooting\n"
        "out_of_corpus:\n"
        "  - question: B\n"
        "    why: x\n",
        encoding="utf-8",
    )
    assert calibration_questions(path) == frozenset({"A", "B"})


def test_calibration_questions_reads_the_real_file():
    # the real file has 16 + 13; if it ever shrinks silently, the held-out
    # guarantee in task 3 quietly weakens
    assert len(calibration_questions()) == 29
