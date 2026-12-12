"""Day 18 — migration 011 and per-shot prediction storage.

Two decisions this file pins, both measured rather than assumed:

* **No foreign key to `football.shots`.** Postgres refuses `TRUNCATE` on a
  table another table references -- verified on throwaway tables:
  `cannot truncate a table referenced in a foreign key constraint`.
  `src/football_ai/data/load.py:135` issues a plain `truncate table` and
  `shots` is in the ETL's list, so an FK here would break `make etl` and
  `make setup`, and only the next time ETL ran. `data_quality` already
  establishes the "not an ETL fact table" class. Integrity is this file's job
  instead (`count_orphans`).
* **`football_ro` cannot read the table.** `infra/migrations/001_schema.sql:426`
  grants SELECT on later tables to the read-only role by default, so doing
  nothing would expose a second `xg` to the text-to-SQL agent -- one name with
  two definitions. Granting access becomes a deliberate act.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest

from football_ai.data.db import connect, etl_dsn, readonly_dsn
from football_ai.ml.xg.persist import (
    PredictionRow,
    count_orphans,
    model_version,
    persist,
    write_predictions,
)

pytestmark = pytest.mark.db


@pytest.fixture
def etl_conn() -> Iterator[psycopg.Connection]:
    """A write connection whose work is rolled back."""
    try:
        connection = connect(etl_dsn())
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no write access: {exc}")
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def ro_conn() -> Iterator[psycopg.Connection]:
    try:
        connection = connect(readonly_dsn())
    except psycopg.OperationalError as exc:  # pragma: no cover - env dependent
        pytest.skip(f"no read-only access: {exc}")
    try:
        yield connection
    finally:
        connection.rollback()
        connection.close()


@pytest.fixture
def sample_rows(etl_conn: psycopg.Connection) -> list[PredictionRow]:
    """Real shot keys, so the orphan check is meaningful rather than vacuous."""
    with etl_conn.cursor() as cur:
        cur.execute(
            "select match_id, event_id, event_id_sub, comp, season "
            "from football.shots where season = '2526' limit 25"
        )
        found = cur.fetchall()
    if not found:  # pragma: no cover - env dependent
        pytest.skip("shots table is empty; run make etl")
    return [
        PredictionRow(
            match_id=row[0],
            event_id=row[1],
            event_id_sub=row[2],
            comp=row[3],
            season=row[4],
            xg_pred=0.12,
        )
        for row in found
    ]


def _primary_key_columns(conn: psycopg.Connection, schema: str, table: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            select a.attname
            from pg_index i
            join pg_class c on c.oid = i.indrelid
            join pg_namespace n on n.oid = c.relnamespace
            join pg_attribute a on a.attrelid = c.oid and a.attnum = any(i.indkey)
            where i.indisprimary and n.nspname = %s and c.relname = %s
            order by array_position(i.indkey, a.attnum)
            """,
            (schema, table),
        )
        return [row[0] for row in cur.fetchall()]


def _foreign_keys(conn: psycopg.Connection, schema: str, table: str) -> list[str]:
    with conn.cursor() as cur:
        cur.execute(
            """
            select con.conname
            from pg_constraint con
            join pg_class c on c.oid = con.conrelid
            join pg_namespace n on n.oid = c.relnamespace
            where con.contype = 'f' and n.nspname = %s and c.relname = %s
            """,
            (schema, table),
        )
        return [row[0] for row in cur.fetchall()]


def _count(conn: psycopg.Connection, model_name: str) -> int:
    with conn.cursor() as cur:
        cur.execute("select count(*) from football.shot_xg where model_name = %s", (model_name,))
        return int(cur.fetchone()[0])


def test_shot_xg_primary_key(etl_conn: psycopg.Connection) -> None:
    assert _primary_key_columns(etl_conn, "football", "shot_xg") == [
        "match_id",
        "event_id",
        "event_id_sub",
        "model_name",
    ]


def test_shot_xg_has_no_foreign_key(etl_conn: psycopg.Connection) -> None:
    # An FK here breaks `make etl`; see this module's docstring.
    assert _foreign_keys(etl_conn, "football", "shot_xg") == []


def test_readonly_role_cannot_read_shot_xg(ro_conn: psycopg.Connection) -> None:
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ro_conn.execute("select 1 from football.shot_xg limit 1")


def test_write_is_idempotent_per_model(
    etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]
) -> None:
    first = write_predictions(etl_conn, model_name="m", model_version="v1", rows=sample_rows)
    second = write_predictions(etl_conn, model_name="m", model_version="v1", rows=sample_rows)
    assert first.rows == second.rows == len(sample_rows)
    assert first.status == "written"
    assert _count(etl_conn, "m") == len(sample_rows)


def test_two_models_coexist(etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]) -> None:
    write_predictions(etl_conn, model_name="a", model_version="v1", rows=sample_rows)
    write_predictions(etl_conn, model_name="b", model_version="v1", rows=sample_rows)
    assert _count(etl_conn, "a") == _count(etl_conn, "b") == len(sample_rows)


def test_rewriting_one_model_leaves_the_other_alone(
    etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]
) -> None:
    write_predictions(etl_conn, model_name="a", model_version="v1", rows=sample_rows)
    write_predictions(etl_conn, model_name="b", model_version="v1", rows=sample_rows)
    write_predictions(etl_conn, model_name="a", model_version="v2", rows=sample_rows[:5])
    assert _count(etl_conn, "a") == 5
    assert _count(etl_conn, "b") == len(sample_rows)


def test_no_orphan_rows_after_a_real_write(
    etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]
) -> None:
    # With no FK, this test is the integrity guarantee.
    write_predictions(etl_conn, model_name="m", model_version="v1", rows=sample_rows)
    assert count_orphans(etl_conn) == 0


def test_orphan_check_actually_detects_an_orphan(
    etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]
) -> None:
    # A checker that can only return zero is indistinguishable from one that
    # never ran.
    rogue = sample_rows[0].model_copy(update={"match_id": -1})
    write_predictions(etl_conn, model_name="m", model_version="v1", rows=[rogue])
    assert count_orphans(etl_conn) == 1


def test_model_version_is_traceable() -> None:
    version = model_version()
    assert version
    assert version != "unknown"


def test_persist_disabled_reports_skipped() -> None:
    result = persist(model_name="m", model_version="v1", rows=[], enabled=False)
    assert result.status == "skipped"
    assert result.rows == 0


def test_persist_reports_failed_instead_of_raising(monkeypatch: pytest.MonkeyPatch) -> None:
    # A completed evaluation must survive a dead database: the numbers are
    # already produced and valuable.
    def _boom(*_args: object, **_kwargs: object) -> None:
        raise psycopg.OperationalError("connection refused")

    monkeypatch.setattr("football_ai.ml.xg.persist.connect", _boom)
    result = persist(
        model_name="m",
        model_version="v1",
        rows=[
            PredictionRow(
                match_id=1,
                event_id=1,
                event_id_sub=0,
                comp="eng",
                season="2526",
                xg_pred=0.1,
            )
        ],
        enabled=True,
    )
    assert result.status == "failed"
    assert result.detail


def test_write_result_reports_the_orphan_count(
    etl_conn: psycopg.Connection, sample_rows: list[PredictionRow]
) -> None:
    # write_predictions alone does not count (it has no connection-wide view
    # obligation); persist does, because that is the path a real run takes.
    result = write_predictions(etl_conn, model_name="m", model_version="v1", rows=sample_rows)
    assert result.orphans is None
    assert count_orphans(etl_conn) == 0
