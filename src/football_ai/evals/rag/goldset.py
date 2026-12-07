"""Parse and validate the RAG gold set and the measurement trap set.

Same posture as evals/sql/goldset.py: the yaml is the artefact, this module
only refuses to load a broken one. Validation is strict because every failure
here is silent downstream - a question with an unknown category vanishes from
the per-shape table, and a gold label pointing at a chunk that no longer
exists scores as a permanent miss that looks like a retrieval regression.

Three sets, three scoring axes:

* `questions.yaml` - answerable questions with chunk-level gold labels, scored
  on recall / MRR / precision.
* `refusals.yaml` - questions whose answer is "that does not exist here", with
  gold labels pointing at the chunk that says so. Scored on recall *and* on
  not abstaining: silence is a failure here, because the corpus holds the
  answer. Added on day 12 (D-037), when kb/scope-and-limitations.md turned
  nine of the twelve traps into answerable questions.
* `traps.yaml` - questions the corpus neither documents nor denies, scored on
  abstention, which is why its entries carry no gold labels and stay out of
  the recall denominator (the day-6 precedent: `unanswerable` was counted
  separately rather than averaged in).

The split between the last two is the whole point: "abstains correctly" and
"refuses with a citation" are different behaviours, and a single rejection
rate would score the second as a regression of the first.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from football_ai.data.db import REPO_ROOT

_RAG_EVAL_DIR = REPO_ROOT / "evals" / "rag"
QUESTIONS_PATH = _RAG_EVAL_DIR / "questions.yaml"
REFUSALS_PATH = _RAG_EVAL_DIR / "refusals.yaml"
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
class Refusal:
    """A question answered by a passage that states an absence.

    Carries gold labels like a `Question` - it is scored with the same recall
    functions - but no shape `category`: these eleven are all one shape ("does
    X exist?"), and pretending otherwise would put a sixth bar on the
    per-shape table that means nothing. `moved_from` keeps the day 11 trap id,
    so the trap set shrinking from 12 to 4 stays auditable.
    """

    id: str
    question: str
    gold: tuple[GoldChunk, ...]
    moved_from: str
    notes: str
    requires_all: bool = False
    category: str = "refusal"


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
    refusals: tuple[Refusal, ...] = field(default_factory=tuple)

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


def _parse_refusal(raw: Any, position: int) -> Refusal:
    where = f"refusals.yaml[{position}]"
    if not isinstance(raw, dict):
        msg = f"{where}: each entry must be a mapping, got {raw!r}"
        raise ValueError(msg)
    refusal_id = str(_require(raw, "id", where))
    where = f"refusals.yaml[{refusal_id}]"

    raw_gold = _require(raw, "gold", where)
    if not isinstance(raw_gold, list) or not raw_gold:
        msg = f"{where}: gold must be a non-empty list of chunks"
        raise ValueError(msg)

    return Refusal(
        id=refusal_id,
        question=str(_require(raw, "question", where)),
        gold=tuple(_parse_gold_chunk(entry, where) for entry in raw_gold),
        # Required, not optional: this field is the audit trail for the day 12
        # trap-set change, and an entry without it is a question that appeared
        # from nowhere.
        moved_from=str(_require(raw, "moved_from", where)),
        notes=str(raw.get("notes", "")),
        requires_all=bool(raw.get("requires_all", False)),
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


def parse(raw_questions: list, raw_traps: list, raw_refusals: list | None = None) -> GoldSet:
    questions = tuple(
        _parse_question(raw, position) for position, raw in enumerate(raw_questions or [])
    )
    traps = tuple(_parse_trap(raw, position) for position, raw in enumerate(raw_traps or []))
    refusals = tuple(
        _parse_refusal(raw, position) for position, raw in enumerate(raw_refusals or [])
    )

    # One id namespace across all three files: the report joins per-question
    # rows by id, and a collision would silently merge two suites' results.
    seen: set[str] = set()
    for entry_id in [q.id for q in questions] + [t.id for t in traps] + [r.id for r in refusals]:
        if entry_id in seen:
            msg = f"duplicate id {entry_id!r} in the gold set"
            raise ValueError(msg)
        seen.add(entry_id)

    return GoldSet(questions=questions, traps=traps, refusals=refusals)


def load(
    questions_path: Path = QUESTIONS_PATH,
    traps_path: Path = TRAPS_PATH,
    refusals_path: Path = REFUSALS_PATH,
) -> GoldSet:
    return parse(
        yaml.safe_load(questions_path.read_text(encoding="utf-8")),
        yaml.safe_load(traps_path.read_text(encoding="utf-8")),
        yaml.safe_load(refusals_path.read_text(encoding="utf-8")),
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
