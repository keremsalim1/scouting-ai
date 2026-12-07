"""The runner against the real corpus and the real embedding model.

`dense` only: it needs bge-m3 but not the cross-encoder, so one model load
instead of two and ~0.3 s per query instead of ~14. What this covers is the
wiring - corpus guard, per-question scoring, the gold set's own shape - not
retrieval quality, which `make eval-rag` measures.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.evals.rag.goldset import load
from football_ai.evals.rag.runner import MIN_REAL_CHUNKS, StaleCorpusError, run_mode

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn(), autocommit=True)
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    with connection.cursor() as cur:
        cur.execute("select count(*) from football.kb_chunks")
        count = cur.fetchone()[0]
    if count < MIN_REAL_CHUNKS:  # pragma: no cover - env dependent
        connection.close()
        pytest.skip(f"kb_chunks has {count} rows, not the real corpus; run `make ingest-kb`")
    yield connection
    connection.close()


@pytest.fixture(scope="module")
def embedder() -> Any:
    from football_ai.rag.embeddings import Embedder

    instance = Embedder()
    try:
        instance.embed(["ısınma"])
    except (ImportError, OSError) as exc:  # pragma: no cover - env dependent
        pytest.skip(f"bge-m3 unavailable: {exc}")
    return instance


def test_run_mode_refuses_a_corpus_that_is_not_the_real_one(embedder):
    # 2 fixture rows would score ~0% recall and read as a retrieval regression
    try:
        conn = connect(etl_dsn())
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no write access: {exc}")
    try:
        with conn.cursor() as cur:
            cur.execute("truncate football.kb_chunks")
        with pytest.raises(StaleCorpusError, match="ingest-kb"):
            run_mode(conn, load(), mode="dense", embed_fn=embedder.embed)
    finally:
        conn.rollback()  # the real corpus survives
        conn.close()


def test_run_mode_over_the_real_corpus_produces_a_score_per_question(ro_conn, embedder):
    gold = load()
    suite = run_mode(ro_conn, gold, mode="dense", embed_fn=embedder.embed)
    # Counted against the loaded gold set, not against literals: day 12 moved
    # nine questions from traps.yaml to refusals.yaml (D-037), and a hardcoded
    # 12 would have failed for the one reason that is not a defect.
    assert len(suite.results) == len(gold.questions) == 50
    assert len(suite.traps) == len(gold.traps)
    assert len(suite.refusals) == len(gold.refusals)
    assert all(0.0 <= r.recall <= 1.0 for r in suite.refusals)
    assert all(0.0 <= r.recall <= 1.0 for r in suite.results)
    assert all(0.0 <= r.context_precision <= 1.0 for r in suite.results)
    assert all(r.seconds > 0 for r in suite.results)
    assert suite.thresholds_enabled is True


def test_thresholds_off_never_abstains_on_the_real_corpus(ro_conn, embedder):
    # with both thresholds at 0.0 every query returns passages, so recall
    # measures ranking alone - that is the point of the paired run
    suite = run_mode(
        ro_conn, load(), mode="dense", embed_fn=embedder.embed, thresholds_enabled=False
    )
    assert not any(r.abstained for r in suite.results)
    assert not any(t.abstained for t in suite.traps)
    assert not any(r.abstained for r in suite.refusals)
