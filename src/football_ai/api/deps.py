"""Settings, connections and the two model singletons.

The dependencies here manage resource lifetimes:

* **Connections are per request and short-lived.** A profile call is ~330 ms
  and the queries are read-only, so a pool buys nothing we can measure while
  adding a second thing that can be mis-shared across threads.
* **The API connects as `football_ro`.** That role can describe the schema
  and run generated SQL. Owner credentials are reserved for maintenance.
* **The embedding and reranking models are process-wide and lazy.** Together
  they are ~4.5 GB. Building them per request would make `/kb/ask` unusable;
  building them at import time would make `--help`, the unit tests and the
  `/health` probe pay for a download they never use.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from threading import Lock
from typing import Annotated, Any

import psycopg
from fastapi import Depends, HTTPException, Query, Request

from football_ai.data.db import connect, load_env, readonly_dsn
from football_ai.naming import (
    UnknownCompetitionError,
    UnknownSeasonError,
    normalize_comp,
    normalize_season,
)
from football_ai.observability import RequestTrace
from football_ai.rag.config import RagConfig
from football_ai.rag.config import load as load_rag_config

# The season is frozen (CLAUDE.md): one completed season, fully reloaded. It
# is a query default rather than a hardcoded filter so that the endpoints stay
# honest about which season a number describes. Written the way a human writes
# it; `season_code` turns it into the stored `2526`.
DEFAULT_SEASON = "2025/26"


@dataclass
class ModelCache:
    """Lazily built, process-wide embedder and reranker.

    Guarded by a lock: uvicorn runs sync endpoints in a thread pool, so two
    concurrent first requests would otherwise each build a wrapper. The
    wrappers hold their own lock around the weights, which load on first use.
    """

    rag_config: RagConfig
    _embedder: Any | None = None
    _reranker: Any | None = None
    _lock: Lock = field(default_factory=Lock)

    def embed_fn(self) -> Any:
        with self._lock:
            if self._embedder is None:
                from football_ai.rag.embeddings import Embedder

                self._embedder = Embedder()
        return self._embedder.embed

    def rerank_fn(self) -> Any:
        with self._lock:
            if self._reranker is None:
                from football_ai.rag.rerank import Reranker

                self._reranker = Reranker(model_name=self.rag_config.rerank_model)
        return self._reranker.score

    @property
    def embedder_loaded(self) -> bool:
        return self._embedder is not None and self._embedder.loaded

    @property
    def reranker_loaded(self) -> bool:
        return self._reranker is not None and self._reranker.loaded

    def warm(self) -> None:
        """Load both models by using them, so the first visitor does not wait."""
        self.embed_fn()(["warm-up"])
        self.rerank_fn()("warm-up", ["warm-up"])


def _open(dsn: str, *, autocommit: bool) -> Iterator[psycopg.Connection]:
    try:
        conn = connect(dsn, autocommit=autocommit)
    except psycopg.OperationalError as exc:
        # 503 and not 500: the service is fine, its dependency is down, and
        # the fix ("make db-up") belongs to the operator.
        raise HTTPException(
            status_code=503,
            detail=f"cannot reach the database: {exc}. Start it with `make db-up`.",
        ) from exc
    try:
        yield conn
    finally:
        conn.close()


def readonly_conn() -> Iterator[psycopg.Connection]:
    """SELECT-only connection with the server-side statement timeout."""
    load_env()
    yield from _open(readonly_dsn(), autocommit=True)


def models(request: Request) -> ModelCache:
    return request.app.state.models


def request_trace(request: Request) -> RequestTrace:
    """The record the observability middleware opened for this request.

    No fallback object: if `RequestObservability` is not in the stack, an
    endpoint that thinks it is reporting its token usage is reporting it into
    nothing, and day 21's coverage number would be computed from a log that
    agrees with itself. Failing here makes that a 500 with a traceback rather
    than a quietly incomplete report (day 16's three-valued Langfuse status
    exists for the same reason).
    """
    return request.state.request_trace


def build_model_cache() -> ModelCache:
    return ModelCache(rag_config=load_rag_config())


def max_sql_rows() -> int:
    """Row cap handed to the guard. Env-tunable, never caller-tunable.

    A client that could raise its own limit could ask for the whole `passes`
    table, so this is deliberately not a request parameter.
    """
    from football_ai.sql_agent import guard

    raw = os.environ.get("API_MAX_SQL_ROWS")
    return int(raw) if raw else guard.DEFAULT_LIMIT


def comp_code(
    comp: str = Query(
        min_length=2,
        max_length=40,
        description="Competition: eng | esp | ita, or 'Premier League' | 'La Liga' | 'Serie A'.",
    ),
) -> str:
    """Normalize at the boundary, refuse what cannot be normalized.

    400 rather than an empty 200: `comp = 'Premier League'` matches no rows in
    this dataset, and returning "no such player" for a player who exists is
    the silent wrong answer this project is built to avoid (D-024).
    """
    try:
        return normalize_comp(comp)
    except UnknownCompetitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def optional_comp_code(comp: str | None = None) -> str | None:
    return None if comp is None else comp_code(comp)


def season_code(season: str = DEFAULT_SEASON) -> str:
    try:
        return normalize_season(season)
    except UnknownSeasonError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


ReadOnlyConn = Annotated[psycopg.Connection, Depends(readonly_conn)]
CompCode = Annotated[str, Depends(comp_code)]
OptionalCompCode = Annotated[str | None, Depends(optional_comp_code)]
SeasonCode = Annotated[str, Depends(season_code)]
Models = Annotated[ModelCache, Depends(models)]
Trace = Annotated[RequestTrace, Depends(request_trace)]
