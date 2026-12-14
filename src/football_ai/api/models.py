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
    # Three-valued, for the reason day 16 made it three-valued: `off` and
    # `unavailable` are different operator problems, and a boolean would
    # report the one that needs fixing as the one that was chosen.
    tracing: str = "off"
    requests_recorded: int = 0
    data_attribution: str = ATTRIBUTION


class RequestLogEntry(BaseModel):
    request_id: str
    method: str
    path: str
    status: int
    duration_ms: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = None


class RequestLogResponse(BaseModel):
    """The operator's view of what the process recorded.

    Behind the API key, like every non-probe endpoint. It exists because the
    acceptance criterion is a ratio: a client that knows how many requests it
    issued can only compute coverage if it can read back what the server
    recorded, and correlating by the client's own `X-Request-ID` answers
    "is *this* request findable" rather than "were there as many lines".

    `seen` counts every request since process start, `returned` only those
    still in the ring. Reporting one number for both would let a wrapped
    buffer read as traffic that never arrived.
    """

    seen: int
    capacity: int
    returned: int
    tracing: str = "off"
    records: list[RequestLogEntry]
