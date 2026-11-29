"""Parse and validate the RAG gold set and the measurement trap set.

Same posture as evals/sql/goldset.py: the yaml is the artefact, this module
only refuses to load a broken one. Validation is strict because every failure
here is silent downstream - a question with an unknown category vanishes from
the per-shape table, and a gold label pointing at a chunk that no longer
exists scores as a permanent miss that looks like a retrieval regression.

Two sets, two scoring axes. `questions.yaml` holds answerable questions with
chunk-level gold labels and is scored on recall / MRR / precision.
`traps.yaml` holds questions the corpus deliberately does not cover and is
scored on abstention, which is why its entries carry no gold labels and stay
out of the recall denominator (the day-6 precedent: `unanswerable` was
counted separately rather than averaged in).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from football_ai.data.db import REPO_ROOT

_RAG_EVAL_DIR = REPO_ROOT / "evals" / "rag"
QUESTIONS_PATH = _RAG_EVAL_DIR / "questions.yaml"
TRAPS_PATH = _RAG_EVAL_DIR / "traps.yaml"
CALIBRATION_PATH = _RAG_EVAL_DIR / "abstain_calibration.yaml"

# The five query shapes, each chosen to be hard for a specific component. A
# shape-blind set measures itself: day 10's calibration set was all full
# Turkish sentences and "measured" a cosine gap that did not survive adding
# identifier-shaped queries.
SHAPES: tuple[str, ...] = (
    "identifier",
    "paraphrase",
    "multi_doc",
    "neighbour",
    "plain",
)

# No `wrong_tool` kind. A question like "bu oyuncunun kaç asisti var?" belongs
# to the SQL tool, but the corpus genuinely documents assists, so refusing it
# would need intent classification methodology_search has no mechanism for.
# Tool selection is day 16's acceptance criterion.
TRAP_KINDS: tuple[str, ...] = ("missing_data", "out_of_scope", "unclaimed")


@dataclass(frozen=True)
class GoldChunk:
    doc_id: str
    chunk_index: int


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    category: str
    gold: tuple[GoldChunk, ...]
    requires_all: bool
    notes: str


@dataclass(frozen=True)
class Trap:
    id: str
    question: str
    kind: str
    why: str


@dataclass(frozen=True)
class GoldSet:
    questions: tuple[Question, ...] = field(default_factory=tuple)
    traps: tuple[Trap, ...] = field(default_factory=tuple)

    def by_category(self) -> dict[str, tuple[Question, ...]]:
        grouped: dict[str, list[Question]] = {}
        for question in self.questions:
            grouped.setdefault(question.category, []).append(question)
        return {category: tuple(items) for category, items in grouped.items()}


def _require(mapping: dict[str, Any], key: str, where: str) -> Any:
    if key not in mapping:
        msg = f"{where}: missing required field {key!r}"
        raise ValueError(msg)
    return mapping[key]


def _parse_gold_chunk(raw: Any, where: str) -> GoldChunk:
    if not isinstance(raw, dict):
        msg = f"{where}: each gold entry must be a mapping, got {raw!r}"
        raise ValueError(msg)
    doc_id = str(_require(raw, "doc_id", where))
    index = _require(raw, "chunk_index", where)
    if not isinstance(index, int) or isinstance(index, bool) or index < 0:
        msg = f"{where}: chunk_index must be a non-negative integer, got {index!r}"
        raise ValueError(msg)
    return GoldChunk(doc_id=doc_id, chunk_index=index)


def _parse_question(raw: Any, position: int) -> Question:
    where = f"questions.yaml[{position}]"
    if not isinstance(raw, dict):
        msg = f"{where}: each entry must be a mapping, got {raw!r}"
        raise ValueError(msg)
    question_id = str(_require(raw, "id", where))
    where = f"questions.yaml[{question_id}]"

    category = str(_require(raw, "category", where))
    if category not in SHAPES:
        msg = f"{where}: unknown category {category!r}; expected one of {list(SHAPES)}"
        raise ValueError(msg)

    raw_gold = _require(raw, "gold", where)
    if not isinstance(raw_gold, list) or not raw_gold:
        msg = f"{where}: gold must be a non-empty list of chunks"
        raise ValueError(msg)

    return Question(
        id=question_id,
        question=str(_require(raw, "question", where)),
        category=category,
        gold=tuple(_parse_gold_chunk(entry, where) for entry in raw_gold),
        requires_all=bool(raw.get("requires_all", False)),
        notes=str(raw.get("notes", "")),
    )


def _parse_trap(raw: Any, position: int) -> Trap:
    where = f"traps.yaml[{position}]"
    if not isinstance(raw, dict):
        msg = f"{where}: each entry must be a mapping, got {raw!r}"
        raise ValueError(msg)
    trap_id = str(_require(raw, "id", where))
    where = f"traps.yaml[{trap_id}]"

    kind = str(_require(raw, "kind", where))
    if kind not in TRAP_KINDS:
        msg = f"{where}: unknown kind {kind!r}; expected one of {list(TRAP_KINDS)}"
        raise ValueError(msg)

    return Trap(
        id=trap_id,
        question=str(_require(raw, "question", where)),
        kind=kind,
        why=str(_require(raw, "why", where)),
    )


def parse(raw_questions: list, raw_traps: list) -> GoldSet:
    questions = tuple(
        _parse_question(raw, position) for position, raw in enumerate(raw_questions or [])
    )
    traps = tuple(_parse_trap(raw, position) for position, raw in enumerate(raw_traps or []))

    # One id namespace across both files: the report joins per-question rows by
    # id, and a collision would silently merge a trap with a question.
    seen: set[str] = set()
    for entry_id in [q.id for q in questions] + [t.id for t in traps]:
        if entry_id in seen:
            msg = f"duplicate id {entry_id!r} in the gold set"
            raise ValueError(msg)
        seen.add(entry_id)

    return GoldSet(questions=questions, traps=traps)


def load(questions_path: Path = QUESTIONS_PATH, traps_path: Path = TRAPS_PATH) -> GoldSet:
    return parse(
        yaml.safe_load(questions_path.read_text(encoding="utf-8")),
        yaml.safe_load(traps_path.read_text(encoding="utf-8")),
    )


def calibration_questions(path: Path = CALIBRATION_PATH) -> frozenset[str]:
    """Every question text that set day 10's abstention thresholds.

    Both lists, not just the traps. The 16 covered questions tuned the
    thresholds too, and a threshold decides abstention, which decides
    `recall@5` - so reusing either list would be testing on the training set.
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return frozenset(
        str(entry["question"])
        for key in ("in_corpus", "out_of_corpus")
        for entry in raw.get(key, []) or []
    )
