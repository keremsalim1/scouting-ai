"""Gold set references checked against the live corpus."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from football_ai.data.db import connect, readonly_dsn
from football_ai.evals.rag.goldset import GoldSet, load, parse
from football_ai.evals.rag.validate import corpus_findings

pytestmark = pytest.mark.db

_MIN_REAL_CHUNKS = 25


@pytest.fixture(scope="module")
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    with connection.cursor() as cur:
        cur.execute("select count(*) from football.kb_chunks")
        count = cur.fetchone()[0]
    if count < _MIN_REAL_CHUNKS:  # pragma: no cover - env dependent
        connection.close()
        pytest.skip(f"kb_chunks has {count} rows, not the real corpus; run `make ingest-kb`")
    yield connection
    connection.close()


def _goldset(gold: list[dict[str, Any]]) -> GoldSet:
    return parse(
        [
            {
                "id": "plain-01",
                "question": "soru",
                "category": "plain",
                "gold": gold,
            }
        ],
        [],
    )


def test_corpus_findings_flags_a_chunk_that_does_not_exist(ro_conn):
    # the day-6 lesson: a re-chunk rots the gold set, and it must say so rather
    # than silently scoring the question as a miss forever
    gold = _goldset([{"doc_id": "shooting", "chunk_index": 99}])
    findings = corpus_findings(ro_conn, gold)
    assert any("shooting" in f and "99" in f for f in findings)


def test_corpus_findings_flags_a_document_that_does_not_exist(ro_conn):
    gold = _goldset([{"doc_id": "no-such-note", "chunk_index": 0}])
    assert any("no-such-note" in f for f in corpus_findings(ro_conn, gold))


def test_corpus_findings_accepts_a_reference_that_resolves(ro_conn):
    assert corpus_findings(ro_conn, _goldset([{"doc_id": "shooting", "chunk_index": 0}])) == []


def test_corpus_findings_accepts_the_real_gold_set(ro_conn):
    assert corpus_findings(ro_conn, load()) == []
