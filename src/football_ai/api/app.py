"""FastAPI application: six tools, one agent, one privilege boundary.

Design notes worth keeping:

**The endpoints are thin on purpose.** Each one validates parameters, calls a
tool that was measured on an earlier day, and maps its exceptions onto status
codes. No endpoint computes a football number, because then the number would
have two definitions (CLAUDE.md: the LLM - and by extension the transport -
produces no numbers). `/agent` is the one endpoint that chooses *which* tool
to call, and it returns the whole tool trace so the claim above stays
checkable.

**Every failure gets a status code that says whose problem it is.** 404 means
"no such player in that competition and season"; 422 means "that player exists
but is below the minutes threshold, so the answer would be noise" (day 8); 503
means "the data is not built - run `make build-vectors` or `make ingest-kb`";
400 means the model wrote SQL the guard refused, with the refusal attached;
502 means the provider failed. An empty 200 is never an answer.

**Abstaining is a 200, not an error.** `/kb/ask` returning
`abstained: true` is day 10's measured behaviour working, so it keeps the
success code and the caller reads the flag - exactly as `make kb-search` does.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import matplotlib

# This module is uvicorn's entry point, which makes it the right place to
# pick a backend and `football_ai.scouting.shotmap` the wrong one (day 12).
# It matters from day 15 on: `/agent` can call `make_chart`, and matplotlib's
# default here is TkAgg, which tries to open a window from a worker thread.
matplotlib.use("Agg")

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Path, Query, Request
from fastapi.responses import JSONResponse
from fastapi.security import APIKeyHeader
from psycopg.rows import dict_row

from football_ai import __version__
from football_ai.agents.config import load as load_agent_config
from football_ai.agents.graph import run_agent
from football_ai.agents.llm import LiteLLMToolClient, ToolCallingUnsupported
from football_ai.agents.state import AgentRun
from football_ai.agents.tools import ToolContext
from football_ai.api.budget import BudgetExceeded, LlmBudget, UnpricedModel
from football_ai.api.deps import (
    CompCode,
    Models,
    OptionalCompCode,
    ReadOnlyConn,
    SeasonCode,
    Trace,
    build_model_cache,
    max_sql_rows,
)
from football_ai.api.models import (
    AgentRequest,
    HealthResponse,
    KbRequest,
    PlayerHit,
    RequestLogEntry,
    RequestLogResponse,
    SqlRequest,
    SqlResponse,
)
from football_ai.api.security import API_KEY_HEADER, RequestProtection, SecuritySettings
from football_ai.metrics import load as load_metrics
from football_ai.observability import (
    REQUEST_LOG,
    RequestLog,
    RequestObservability,
    RequestTrace,
)
from football_ai.rag.config import VALID_MODES
from football_ai.rag.retrieval import MethodologySearchResult, methodology_search
from football_ai.rag.search import EmptyCorpusError, TextSearchConfigMismatchError
from football_ai.scouting import narrative as narrative_module
from football_ai.scouting.narrative import NarrativeUnavailable, write_narrative
from football_ai.scouting.profile import PlayerNotFoundError, PlayerProfile, player_profile
from football_ai.scouting.report import ScoutingReport, scouting_report
from football_ai.scouting.similarity import (
    WEIGHTINGS,
    PlayerNotQualifiedError,
    SimilarityResult,
    StaleVectorsError,
    similar_players,
)
from football_ai.scouting.xg import PlayerNotFoundError as XgPlayerNotFoundError
from football_ai.scouting.xg import XgAnalysis, xg_analysis
from football_ai.sql_agent import generate
from football_ai.tracing import enable as enable_tracing

TITLE = "Football Intelligence AI"
WARM_ENV = "API_WARM_MODELS"

logger = logging.getLogger("football_ai.api")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.models = build_model_cache()
    if os.environ.get(WARM_ENV) == "1":
        try:
            app.state.models.warm()
        except Exception:
            # Profiles, reports, xG and SQL need neither model, so the API
            # starts anyway; `/health` keeps saying they are not loaded.
            logger.exception("model warm-up failed")
    yield


def create_app(
    *,
    security: SecuritySettings | None = None,
    request_log: RequestLog | None = None,
    observe: bool = True,
    budget: LlmBudget | None = None,
) -> FastAPI:
    app = FastAPI(
        title=TITLE,
        version=__version__,
        description=(
            "Scouting tools over OpenPlay 2025/26 (Premier League, La Liga, Serie A). "
            "Data: openplay (Noah Bair), CC-BY 4.0."
        ),
        lifespan=lifespan,
    )
    log = request_log if request_log is not None else REQUEST_LOG
    tracing = enable_tracing(tags=["api", "day21"])
    app.state.request_log = log
    app.state.tracing = tracing
    spend = budget if budget is not None else LlmBudget.from_env()
    app.state.llm_budget = spend

    def note_usage(trace: RequestTrace, client: object) -> None:
        """Bill one LLM client to the request log and to the budget.

        `getattr` because the client is replaceable - an offline double
        reports no usage, the same state day 5's `_record_usage` represents
        as zero when a provider omits the block.
        """
        usage = (
            getattr(client, "model", "unknown"),
            getattr(client, "prompt_tokens", 0),
            getattr(client, "completion_tokens", 0),
        )
        if usage[1] or usage[2]:
            trace.note_llm(*usage)
            spend.record(*usage)

    @app.exception_handler(BudgetExceeded)
    async def budget_spent(request: Request, exc: BudgetExceeded) -> JSONResponse:
        # 402 and not 429: 429 already means "slow down" (day 19) and "the
        # provider's quota is gone", and waiting fixes neither of this.
        return JSONResponse({"detail": str(exc)}, status_code=402)

    @app.exception_handler(UnpricedModel)
    async def model_unpriced(request: Request, exc: UnpricedModel) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    app.add_middleware(RequestProtection, settings=security)
    # Added last, so it is outermost: Starlette applies `user_middleware` in
    # reverse, and only the outermost layer sees the requests `RequestProtection`
    # rejects with 401/429/413. A coverage figure that silently excluded those
    # would be "100% of the requests that got past the guard" (day 19), which
    # is not what the criterion says. `observe=False` exists so a test can
    # prove the difference rather than trust this comment.
    if observe:
        app.add_middleware(RequestObservability, log=log)
    # Middleware enforces the key before body parsing. The dependency
    # advertises the same header to OpenAPI and Swagger UI.
    api_key_docs = [Depends(APIKeyHeader(name=API_KEY_HEADER, auto_error=False))]

    @app.get("/health", response_model=HealthResponse, tags=["ops"])
    def health(conn: ReadOnlyConn, cache: Models) -> HealthResponse:
        """Probe the dependency, not the process.

        A reachable Postgres with an empty corpus would answer every
        methodology question with silence and look healthy doing it, so the
        counts are reported rather than assumed.
        """
        with conn.cursor() as cur:
            cur.execute("select count(*) from kb_chunks")
            chunks = cur.fetchone()[0]
            cur.execute("select count(*) from player_vectors")
            vectors = cur.fetchone()[0]
        degraded = chunks == 0 or vectors == 0
        return HealthResponse(
            status="degraded" if degraded else "ok",
            database="ok",
            corpus_chunks=chunks,
            vectors=vectors,
            embedder_loaded=cache.embedder_loaded,
            reranker_loaded=cache.reranker_loaded,
            tracing=tracing.state,
            requests_recorded=log.seen,
        )

    @app.get(
        "/ops/requests",
        response_model=RequestLogResponse,
        tags=["ops"],
        dependencies=api_key_docs,
    )
    def request_log_view(limit: int = Query(default=200, ge=1, le=2000)) -> RequestLogResponse:
        """What this process recorded, newest last.

        Not public like `/health`: it carries paths, status codes and the
        caller's own correlation ids. Behind the same key as every other
        endpoint, and capped, because an operator view that can return an
        unbounded buffer is a second way to ask for the whole table.
        """
        records = log.records()[-limit:]
        return RequestLogResponse(
            seen=log.seen,
            capacity=log.capacity,
            returned=len(records),
            tracing=tracing.state,
            records=[
                RequestLogEntry(
                    request_id=record.request_id,
                    method=record.method,
                    path=record.path,
                    status=record.status,
                    duration_ms=round(record.duration_ms, 2),
                    prompt_tokens=record.prompt_tokens,
                    completion_tokens=record.completion_tokens,
                    cost_usd=record.cost_usd,
                )
                for record in records
            ],
        )

    @app.post("/sql", response_model=SqlResponse, tags=["sql"], dependencies=api_key_docs)
    def sql(
        payload: SqlRequest,
        read_conn: ReadOnlyConn,
        trace: Trace,
    ) -> SqlResponse:
        """Natural language in, guarded SELECT out, rows back.

        The read-only role can describe every allowed relation and execute
        the guarded query on the same connection.
        """
        row_limit = max_sql_rows()
        client = generate.LiteLLMClient()
        spend.check(client.model)
        started = time.perf_counter()
        try:
            result, rows, columns = generate.run(
                payload.question,
                read_conn=read_conn,
                client=client,
                max_rows=row_limit,
            )
        except generate.QuotaExhausted as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except psycopg.Error as exc:
            # The guard passed and Postgres still refused: a wrong column
            # name, a type mismatch. That is a bad question-to-SQL mapping,
            # not a server fault, so it is reported as such with the reason.
            raise HTTPException(
                status_code=400, detail=f"the generated SQL failed to execute: {exc}"
            ) from exc
        finally:
            # In `finally` because a refused or failed request spent tokens
            # too. Billing the cost report only for the answers that came
            # back would understate exactly the runs worth investigating.
            note_usage(trace, client)
        elapsed = time.perf_counter() - started

        if not result.ok or result.sql is None:
            detail = result.error or "no query was produced"
            # No attempt recorded means no answer ever arrived - the provider
            # failed rather than the model writing something unacceptable.
            # Day 6 reads the same signal to separate infra_error from a miss.
            status = 502 if not result.attempts else 400
            raise HTTPException(status_code=status, detail=detail)

        return SqlResponse(
            question=payload.question,
            sql=result.sql,
            columns=columns or [],
            rows=[list(row) for row in (rows or [])],
            row_count=len(rows or []),
            row_limit=row_limit,
            repairs_used=result.repairs_used,
            model=client.model,
            elapsed_s=round(elapsed, 3),
        )

    @app.get(
        "/players",
        response_model=list[PlayerHit],
        tags=["scouting"],
        dependencies=api_key_docs,
    )
    def players(
        conn: ReadOnlyConn,
        comp: OptionalCompCode,
        season: SeasonCode,
        q: str = Query(min_length=2, max_length=60),
        limit: int = Query(default=20, ge=1, le=100),
    ) -> list[PlayerHit]:
        """Name to player_id, so nothing downstream has to guess an id.

        Reads `player_season`, not `player_season_club`: this is a season-level
        lookup and the club view would list a transferred player twice under
        the same id, which is the duplicate day 3 split the views to avoid.
        `minutes_played` is returned so the caller can see, before asking for
        a profile, which rows will come back with null percentiles.
        """
        sql_text = """
            select player_id, player, teams, comp, season, position_group,
                   minutes_played, matches,
                   minutes_played >= %(min_minutes)s as qualified
            from player_season
            where player ilike %(pattern)s
              and season = %(season)s
              and (%(comp)s::text is null or comp = %(comp)s)
            order by minutes_played desc
            limit %(limit)s
        """
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                sql_text,
                {
                    "pattern": f"%{q}%",
                    "season": season,
                    "comp": comp,
                    "limit": limit,
                    "min_minutes": load_metrics().min_minutes,
                },
            )
            return [PlayerHit(**row) for row in cur.fetchall()]

    @app.get(
        "/players/{player_id}/profile",
        response_model=PlayerProfile,
        tags=["scouting"],
        dependencies=api_key_docs,
    )
    def profile(
        conn: ReadOnlyConn,
        comp: CompCode,
        season: SeasonCode,
        player_id: int = Path(ge=1),
    ) -> PlayerProfile:
        """Day 7's profile. Players below 900 minutes get one too, with the
        sample warning and null percentiles that say so."""
        try:
            return player_profile(conn, player_id, comp, season)
        except PlayerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get(
        "/players/{player_id}/similar",
        response_model=SimilarityResult,
        tags=["scouting"],
        dependencies=api_key_docs,
    )
    def similar(
        conn: ReadOnlyConn,
        comp: CompCode,
        season: SeasonCode,
        player_id: int = Path(ge=1),
        n: int = Query(default=10, ge=1, le=50),
        weighting: str = "role",
    ) -> SimilarityResult:
        """Day 8's neighbours. `weighting` defaults to `role` because that is
        the configuration the position-consistency run scored highest."""
        if weighting not in WEIGHTINGS:
            raise HTTPException(
                status_code=400,
                detail=f"unknown weighting {weighting!r}; expected one of {sorted(WEIGHTINGS)}",
            )
        try:
            return similar_players(conn, player_id, comp, season, n=n, weighting=weighting)
        except PlayerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PlayerNotQualifiedError as exc:
            # 422, not 404: the player is real and has a profile. What cannot
            # be done is rank similarity on a sample that small.
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except StaleVectorsError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.get(
        "/players/{player_id}/xg",
        response_model=XgAnalysis,
        tags=["scouting"],
        dependencies=api_key_docs,
    )
    def xg(
        conn: ReadOnlyConn,
        comp: CompCode,
        season: SeasonCode,
        player_id: int = Path(ge=1),
    ) -> XgAnalysis:
        """Day 15's shot-level xG reading, including every shot.

        The shots come back as data, not as an image. A `/shotmap.png`
        endpoint was the obvious alternative and it would have put the
        drawing rules in the API, where the UI could not reach them - the
        radar already works the other way round (day 12: Streamlit validates
        the JSON into a Pydantic model and draws it), and one kind of
        artefact rendered in two places is two standards.

        No 422 here, for the same reason `/report` has none: there is no
        minutes threshold on a sum of shots that were actually taken, and the
        simulation states its own uncertainty instead of being withheld.
        """
        try:
            return xg_analysis(conn, player_id, comp, season)
        except XgPlayerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get(
        "/players/{player_id}/report",
        response_model=ScoutingReport,
        tags=["scouting"],
        dependencies=api_key_docs,
    )
    def report(
        conn: ReadOnlyConn,
        comp: CompCode,
        season: SeasonCode,
        trace: Trace,
        player_id: int = Path(ge=1),
        n_similar: int = Query(default=5, ge=1, le=25),
        narrative: bool = Query(
            default=False,
            description=(
                "Add the model-written commentary. Off by default: the evidence "
                "report is free and deterministic, the commentary costs a call."
            ),
        ),
    ) -> ScoutingReport:
        """Day 14's report. Evidence always; prose only when asked for.

        The default is off because the two halves have different costs and
        different failure modes. The evidence half is a database read that
        cannot fail halfway; the prose half is a provider call that can be
        rate-limited, and a report standard that only renders when an LLM is
        reachable is not a standard.

        There is no 422 here, unlike `/players/{id}/similar`. A player below
        the minutes threshold is exactly the case day 14's acceptance
        criterion names: the report is produced, the percentiles are null and
        the sample warning says why. Refusing would delete the one artefact
        that explains the refusal.

        A narrative that will not parse after one repair is a 502: the caller
        asked for commentary, and the same report without the flag returns
        the evidence immediately.
        """
        narrator = None
        if narrative:
            # Built through the module attribute, not a name bound at import
            # time: `write_narrative` has always constructed its default this way
            # and the tests patch it there. Importing the class directly moved the
            # injection point, and a database test that meant to use a stub called
            # the live provider instead - caught by the test asserting the model
            # name, which is the only reason it did not pass silently.
            narrator = narrative_module.LiteLLMNarrativeClient()
            spend.check(narrator.model)
        try:
            built = scouting_report(conn, player_id, comp, season, n_similar=n_similar)
        except PlayerNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        if narrator is None:
            return built
        try:
            return write_narrative(built, client=narrator)
        except generate.QuotaExhausted as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except NarrativeUnavailable as exc:
            # 502 rather than a silent evidence-only report: the caller asked
            # for the commentary and has to know it is missing. The evidence
            # is one request away without the flag.
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        finally:
            note_usage(trace, narrator)

    @app.post(
        "/kb/ask",
        response_model=MethodologySearchResult,
        tags=["rag"],
        dependencies=api_key_docs,
    )
    def kb_ask(payload: KbRequest, conn: ReadOnlyConn, cache: Models) -> MethodologySearchResult:
        """Day 10's retrieval: cited passages, or a measured silence.

        The default is `hybrid_rerank` because it is the only mode whose
        abstention is trustworthy (cosine distributions overlap - D-035). It
        costs ~14 s on CPU, and a caller who needs sub-second answers can ask
        for `dense` knowing abstention becomes approximate.
        """
        mode = payload.mode or "hybrid_rerank"
        if mode not in VALID_MODES:
            raise HTTPException(
                status_code=400,
                detail=f"unknown mode {mode!r}; expected one of {sorted(VALID_MODES)}",
            )
        rerank_fn = cache.rerank_fn() if mode == "hybrid_rerank" else None
        try:
            return methodology_search(
                conn,
                payload.query,
                embed_fn=cache.embed_fn(),
                rerank_fn=rerank_fn,
                mode=mode,
                config=cache.rag_config,
            )
        except EmptyCorpusError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except TextSearchConfigMismatchError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/agent", response_model=AgentRun, tags=["agent"], dependencies=api_key_docs)
    def agent(
        payload: AgentRequest,
        read_conn: ReadOnlyConn,
        cache: Models,
        season: SeasonCode,
        trace: Trace,
    ) -> AgentRun:
        """Day 13's agent: it picks the tools, the tools produce the numbers.

        The whole trace comes back, not just the prose. "The LLM produces no
        numbers" is only a checkable claim if what each tool returned sits
        next to the sentence written from it - day 14's report schema and day
        17's numeric validator both read `tool_calls`.

        Status codes follow the same rule as the rest of the API: the code
        says whose problem it is. 409 is the agent's own loop giving up at its
        budget; 502 is the provider; 503 is a misconfigured model that cannot
        call tools at all; 429 is the daily quota. An empty 200 is never an
        answer, which is why a step limit is not one.
        """
        # Both clients are built here so both can be billed. The `sql_query`
        # tool makes its own model calls, and left to create its own client it
        # spent tokens that no report since day 13 has seen.
        client = LiteLLMToolClient()
        sql_client = generate.LiteLLMClient()
        spend.check(client.model, sql_client.model)
        ctx = ToolContext(
            read_conn=read_conn,
            sql_client=sql_client,
            season=season,
            config=load_agent_config(),
            # Wrapped rather than resolved: `cache.embed_fn()` builds bge-m3
            # and the reranker on first use (~4.5 GB, ~30 s). Resolving them
            # here would make every `/agent` request pay for retrieval even
            # when the agent answers from `sql_query` alone.
            embed_fn=lambda texts: cache.embed_fn()(texts),
            rerank_fn=lambda query, passages: cache.rerank_fn()(query, passages),
            rag_config=cache.rag_config,
        )
        try:
            run = run_agent(payload.question, ctx=ctx, client=client)
        except generate.QuotaExhausted as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except ToolCallingUnsupported as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        finally:
            # Both clients live for one request, so their counters are this
            # run's own usage. In `finally`: a run the quota stopped halfway
            # has already spent what it spent.
            note_usage(trace, client)
            note_usage(trace, sql_client)

        if run.status == "step_limit":
            raise HTTPException(
                status_code=409,
                detail={
                    "message": run.error,
                    "steps_used": run.steps_used,
                    "max_steps": run.max_steps,
                    "tools_used": run.tools_used,
                },
            )
        if run.status == "failed":
            raise HTTPException(status_code=502, detail=run.error or "the agent produced no answer")
        return run

    return app


app = create_app()
