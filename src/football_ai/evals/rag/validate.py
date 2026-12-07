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

from football_ai.evals.rag.goldset import SHAPES, GoldSet

# The spec fixes ten questions per shape.
QUESTIONS_PER_SHAPE = 10

# Day 11's spec fixed four traps per kind. Day 12 broke that on purpose: once
# kb/scope-and-limitations.md documented the project's boundaries, nine of the
# twelve traps had answers and moved to refusals.yaml (D-037), leaving only
# `unclaimed` capabilities. Padding the vacated kinds back to four would mean
# writing traps for questions the corpus now answers - the exact dishonesty
# day 11's trap rewrite removed. So the check is a floor on the total, and the
# report prints the count beside the rate because n=4 means 25 points each.
MIN_TRAPS = 4

# Enough that one question is not a tenth of the number, and every entry has a
# real `moved_from` provenance rather than being invented to pad the suite.
MIN_REFUSALS = 8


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
    for refusal in gold.refusals:
        if refusal.question in calibration:
            findings.append(
                f"{refusal.id}: refusal question is reused from the calibration set, "
                "which set the thresholds in config/rag.yaml - measuring on it is "
                "testing on the training set"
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
    refusal_texts = [r.question for r in gold.refusals]
    # Every pair, not just question-vs-trap. The day 12 split moved nine
    # questions between files, and a text left behind in both would be scored
    # under two opposite definitions of correct - silence and citation.
    for left, right, label in (
        (question_texts, trap_texts, "a question and a trap"),
        (question_texts, refusal_texts, "a question and a refusal"),
        (refusal_texts, trap_texts, "a refusal and a trap"),
    ):
        for text in set(left) & set(right):
            findings.append(f"question text appears as both {label}: {text!r}")
    for texts, label in (
        (question_texts, "questions"),
        (trap_texts, "traps"),
        (refusal_texts, "refusals"),
    ):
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
    if len(gold.traps) < MIN_TRAPS:
        findings.append(
            f"traps.yaml has {len(gold.traps)} traps, expected at least {MIN_TRAPS}; "
            "below that the rejection rate moves more than 25 points per question"
        )
    if len(gold.refusals) < MIN_REFUSALS:
        findings.append(
            f"refusals.yaml has {len(gold.refusals)} questions, expected at least {MIN_REFUSALS}"
        )

    # A refusal whose gold chunk is not in a note that *states an absence* is
    # mislabelled, and the cheapest proxy for that is provenance: every entry
    # must name the trap it replaced.
    for refusal in gold.refusals:
        if not refusal.moved_from.strip():
            findings.append(
                f"{refusal.id}: moved_from is empty, so where this question came "
                "from is unauditable"
            )

    return findings


def corpus_findings(conn: psycopg.Connection, gold: GoldSet) -> list[str]:
    """Every gold reference that does not resolve against football.kb_chunks."""
    with conn.cursor() as cur:
        cur.execute("select doc_id, chunk_index from football.kb_chunks")
        existing = {(row[0], row[1]) for row in cur.fetchall()}

    findings: list[str] = []
    # Both labelled suites: a rotted label in refusals.yaml would score as a
    # permanent miss and read as the scope note never being retrieved.
    for labelled in (*gold.questions, *gold.refusals):
        for chunk in labelled.gold:
            if (chunk.doc_id, chunk.chunk_index) not in existing:
                findings.append(
                    f"{labelled.id}: gold chunk {chunk.doc_id}:{chunk.chunk_index} "
                    "is not in kb_chunks - the corpus was re-chunked, or the label "
                    "is wrong; run `make ingest-kb` and re-check the label"
                )
    return findings
