"""Make the gold set validate itself.

Day 6's lesson, in one line: the largest single accuracy gain came from
fixing the benchmark, not the model, and the gold-set validator found five
errors in its own first run. The failures this catches are all silent - a
rotted chunk reference scores as a permanent miss that reads like a retrieval
regression, and a question reused from the calibration set inflates the
numbers without leaving a trace.

Two functions because they need different things: `structural_findings` reads
only the yaml and therefore runs in CI, while `corpus_findings` needs a live
`kb_chunks` and cannot.

Both return finding strings rather than raising. A validator that stops at the
first problem makes the author fix them one run at a time.
"""

from __future__ import annotations

import psycopg

from football_ai.evals.rag.goldset import SHAPES, TRAP_KINDS, GoldSet

# The spec fixes ten questions per shape and four traps per kind.
QUESTIONS_PER_SHAPE = 10
TRAPS_PER_KIND = 4


def structural_findings(gold: GoldSet, *, calibration: frozenset[str], top_n: int) -> list[str]:
    findings: list[str] = []

    for question in gold.questions:
        if question.question in calibration:
            findings.append(
                f"{question.id}: question is reused from the calibration set, which "
                "set the thresholds in config/rag.yaml - measuring on it is testing "
                "on the training set"
            )
    for trap in gold.traps:
        if trap.question in calibration:
            findings.append(
                f"{trap.id}: trap is reused from the calibration set, which set the "
                "thresholds in config/rag.yaml - measuring on it is testing on the "
                "training set"
            )

    for question in gold.questions:
        distinct = len(set(question.gold))
        if question.requires_all and distinct < 2:
            findings.append(
                f"{question.id}: requires_all with {distinct} gold chunk means "
                "nothing; drop the flag or add the other chunk"
            )
        if question.requires_all and distinct > top_n:
            findings.append(
                f"{question.id}: requires_all needs {distinct} chunks but top_n is "
                f"{top_n}, so the question can never score - it would depress the "
                "number permanently"
            )

    question_texts = [q.question for q in gold.questions]
    trap_texts = [t.question for t in gold.traps]
    for text in set(question_texts) & set(trap_texts):
        findings.append(f"question text appears as both a question and a trap: {text!r}")
    for texts, label in ((question_texts, "questions"), (trap_texts, "traps")):
        seen: set[str] = set()
        for text in texts:
            if text in seen:
                findings.append(f"duplicate question text in {label}: {text!r}")
            seen.add(text)

    # Coverage is reported, not enforced by raising: the author needs to see
    # every gap in one run while writing the set.
    by_shape = gold.by_category()
    for shape in SHAPES:
        count = len(by_shape.get(shape, ()))
        if count != QUESTIONS_PER_SHAPE:
            findings.append(
                f"shape {shape!r} has {count} questions, expected {QUESTIONS_PER_SHAPE}"
            )
    for kind in TRAP_KINDS:
        count = sum(1 for trap in gold.traps if trap.kind == kind)
        if count != TRAPS_PER_KIND:
            findings.append(f"trap kind {kind!r} has {count} traps, expected {TRAPS_PER_KIND}")

    return findings


def corpus_findings(conn: psycopg.Connection, gold: GoldSet) -> list[str]:
    """Every gold reference that does not resolve against football.kb_chunks."""
    with conn.cursor() as cur:
        cur.execute("select doc_id, chunk_index from football.kb_chunks")
        existing = {(row[0], row[1]) for row in cur.fetchall()}

    findings: list[str] = []
    for question in gold.questions:
        for chunk in question.gold:
            if (chunk.doc_id, chunk.chunk_index) not in existing:
                findings.append(
                    f"{question.id}: gold chunk {chunk.doc_id}:{chunk.chunk_index} "
                    "is not in kb_chunks - the corpus was re-chunked, or the label "
                    "is wrong; run `make ingest-kb` and re-check the label"
                )
    return findings
