"""Request and response schemas for the two endpoints that need their own.

`/players/{id}/profile` and `/players/{id}/similar` return the day 7/8 Pydantic
models unchanged - re-declaring them here would create a second definition of
the same contract, and the one that drifts is always the copy. Only `/sql` and
`/kb/ask` need shapes of their own, because neither tool returns a model: one
returns `(SqlResult, rows, columns)` and the other needs its timing recorded.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from pydantic import BaseModel, Field

ATTRIBUTION = "openplay (Noah Bair)"


class SqlRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class SqlResponse(BaseModel):
    """The generated query, its result, and how it got there.

    `sql` is always returned on success: a user who cannot see the query
    cannot check the number, and "the LLM does not produce numbers" is only
    verifiable if the path to each number is visible.
    """

    question: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    row_count: int
    row_limit: int
    repairs_used: int
    model: str
    elapsed_s: float
    data_attribution: str = ATTRIBUTION
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class PlayerHit(BaseModel):
    """One row of the name lookup.

    Not in the day 12 endpoint list, and added anyway: every other endpoint
    takes a `player_id`, and without a way to turn a name into one the UI
    would have to spend an LLM call on "which id is Rodri" - or hardcode ids,
    which the full-reload ETL invalidates. Pure lookup, no analysis.
    """

    player_id: int
    player: str
    teams: str
    comp: str
    season: str
    position_group: str
    minutes_played: int
    matches: int
    qualified: bool


class KbRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    mode: str | None = None


class AgentRequest(BaseModel):
    """One question for the day 13 agent.

    No tool list, no step budget, no model: all three are server-side config.
    A caller who could raise the step budget could spend the project's whole
    LLM allowance on one question, and a caller who could pick the tools would
    be doing the planning the agent exists to do.
    """

    question: str = Field(min_length=3, max_length=500)


class HealthResponse(BaseModel):
    """What a probe needs to know before trusting an answer.

    The database is checked with a real query rather than reported from
    config: a reachable Postgres with no rows would otherwise look healthy
    and answer every scouting question with an empty table.
    """

    status: str
    database: str
    corpus_chunks: int | None = None
    vectors: int | None = None
    embedder_loaded: bool = False
    reranker_loaded: bool = False
    data_attribution: str = ATTRIBUTION
