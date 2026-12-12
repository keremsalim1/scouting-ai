"""Storing per-shot predictions, so wiring the model in later is cheap.

Nothing reads `football.shot_xg` yet. That is the point: the day's decision
about whether our xG joins the product is taken with the measured numbers in
hand, and this table means saying yes costs a query rather than a migration.

**Only 2025/26 is written.** The database holds that season alone, so rows for
other seasons would have no parent shots -- orphans by construction. It is also
the only season the product serves.

**`persist` never raises.** By the time it is called the evaluation is finished
and the report is renderable; a dead database or an unapplied migration must not
throw that away. The status is three-valued (`written` / `skipped` / `failed`)
for the reason day 16 made Langfuse three-valued: a run that believes it
persisted and silently did not writes missing data into the record.

**`model_version` names the code and the feature set**, so a stored prediction
can be traced to the fit that produced it. Git SHA alone would miss a changed
feature list in an uncommitted working tree; the feature digest alone would miss
a changed algorithm.
"""

from __future__ import annotations

import hashlib
import subprocess
from typing import TYPE_CHECKING, Literal

import psycopg
from pydantic import BaseModel

from football_ai.data.db import connect, etl_dsn
from football_ai.ml.xg.features import feature_columns

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence

WriteStatus = Literal["written", "skipped", "failed"]

TABLE: str = "football.shot_xg"


class PredictionRow(BaseModel):
    """One shot's predicted goal probability."""

    match_id: int
    event_id: int
    event_id_sub: int
    comp: str
    season: str
    xg_pred: float


class WriteResult(BaseModel):
    """What happened, declared rather than inferred from an absent exception."""

    status: WriteStatus
    rows: int
    orphans: int | None = None
    model_name: str
    model_version: str
    detail: str | None = None


def _git_sha() -> str | None:
    try:
        done = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    sha = done.stdout.strip()
    return sha or None


def model_version() -> str:
    """`<git sha>-<feature digest>`, falling back to the digest alone."""
    digest = hashlib.sha256(
        "|".join(feature_columns(with_big_chance=True)).encode("utf-8")
    ).hexdigest()[:12]
    sha = _git_sha()
    return f"{sha}-{digest}" if sha else f"nogit-{digest}"


def write_predictions(
    conn: psycopg.Connection,
    *,
    model_name: str,
    model_version: str,
    rows: Sequence[PredictionRow],
) -> WriteResult:
    """Replace this model's rows with `rows`, in one transaction."""
    with conn.cursor() as cur:
        cur.execute(f"delete from {TABLE} where model_name = %s", (model_name,))
        if rows:
            with cur.copy(
                f"copy {TABLE} (match_id, event_id, event_id_sub, comp, season, "
                "model_name, model_version, xg_pred) from stdin"
            ) as copy:
                for row in rows:
                    copy.write_row(
                        (
                            row.match_id,
                            row.event_id,
                            row.event_id_sub,
                            row.comp,
                            row.season,
                            model_name,
                            model_version,
                            row.xg_pred,
                        )
                    )
    return WriteResult(
        status="written",
        rows=len(rows),
        model_name=model_name,
        model_version=model_version,
    )


def count_orphans(conn: psycopg.Connection) -> int:
    """Prediction rows with no matching shot.

    Migration 011 has no foreign key on purpose (an FK would break `make etl`),
    so this is the integrity guarantee. It must be able to return non-zero: a
    checker that can only report success is indistinguishable from one that
    never ran, which is why a test deliberately inserts a bad key.
    """
    with conn.cursor() as cur:
        cur.execute(
            f"""
            select count(*)
            from {TABLE} p
            left join football.shots s
              on s.match_id = p.match_id
             and s.event_id = p.event_id
             and s.event_id_sub = p.event_id_sub
            where s.match_id is null
            """
        )
        return int(cur.fetchone()[0])


def persist(
    *,
    model_name: str,
    model_version: str,
    rows: Sequence[PredictionRow],
    enabled: bool,
) -> WriteResult:
    """Write predictions if asked to, and never raise while doing it."""
    if not enabled:
        return WriteResult(
            status="skipped",
            rows=0,
            model_name=model_name,
            model_version=model_version,
            detail="writing not requested (pass --write)",
        )
    try:
        connection = connect(etl_dsn())
    except (psycopg.Error, OSError, RuntimeError) as exc:
        return WriteResult(
            status="failed",
            rows=0,
            model_name=model_name,
            model_version=model_version,
            detail=str(exc),
        )
    try:
        result = write_predictions(
            connection, model_name=model_name, model_version=model_version, rows=rows
        )
        # Migration 011 has no foreign key, so this count *is* the integrity
        # guarantee -- and a checker nothing calls is indistinguishable from one
        # that does not exist. Reported, not asserted: a non-zero count is a
        # finding for the reader, not a reason to throw away a finished run.
        result = result.model_copy(update={"orphans": count_orphans(connection)})
        connection.commit()
        return result
    except (psycopg.Error, OSError) as exc:
        connection.rollback()
        return WriteResult(
            status="failed",
            rows=0,
            model_name=model_name,
            model_version=model_version,
            detail=str(exc),
        )
    finally:
        connection.close()
