"""The six tools the agent is allowed to touch, and nothing else.

Each tool is a thin wrapper over a function that was built and measured on an
earlier day: text-to-SQL (day 5/6), `player_profile` (day 7),
`similar_players` (day 8), `methodology_search` (day 10), `xg_analysis` and
the charts (day 15). The wrapper does three jobs and no football arithmetic:

1. **It turns names into ids.** The model is given a player's name, because
   that is what a question contains, and `resolve_player` is the only place
   that guesses. An ambiguous name is refused with the candidate list rather
   than resolved to the highest-minutes row - picking silently is how a report
   ends up describing a different player with the right name.

2. **It turns exceptions into messages the model can act on.** A missing
   player, a player below the minutes threshold, stale vectors: all of these
   come back as `ToolError`, which the loop writes into the transcript as a
   tool result. This is day 12's status-code discipline moved inside the
   agent - the failure says whose problem it is, and "below 900 minutes" has
   to reach the user as a reason rather than as silence.

3. **It bounds what a result can cost.** Results are compact JSON, trimmed to
   `max_tool_chars`, and truncation is announced in the text. A silently
   truncated metric table is worse than no table: the numbers that survive
   look like the whole picture.

What the tools deliberately do not expose: the retrieval mode (day 10
measured abstention as trustworthy only under `hybrid_rerank`), the SQL row
limit (a caller that can raise its own cap can ask for the whole `passes`
table), the simulation's run count and seed (day 15 computes the run count
from the variance so the stated accuracy holds, and a model that could lower
it would silently trade away the guarantee), and the season (frozen -
CLAUDE.md).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from football_ai.agents.config import AgentConfig
from football_ai.agents.config import load as load_agent_config
from football_ai.data.db import REPO_ROOT
from football_ai.naming import (
    UnknownCompetitionError,
    comp_name,
    normalize_comp,
    season_label,
)
from football_ai.rag.config import RagConfig
from football_ai.rag.retrieval import EmbedFn, RerankFn, methodology_search
from football_ai.scouting.profile import PlayerNotFoundError, player_profile
from football_ai.scouting.similarity import (
    PlayerNotQualifiedError,
    StaleVectorsError,
    similar_players,
)
from football_ai.scouting.xg import PlayerNotFoundError as XgPlayerNotFoundError
from football_ai.scouting.xg import xg_analysis
from football_ai.sql_agent import generate

# Where `make_chart` writes. Under reports/ with every other artefact a day
# produces, so a chart the agent drew and a chart `make xg` drew end up in
# comparable places.
DEFAULT_CHART_DIR = REPO_ROOT / "reports" / "charts"


class ToolError(Exception):
    """A tool refused, and the model is expected to read the reason.

    Not an internal fault: every message raised here is written back into the
    transcript, so it is phrased for the model ("that name matches three
    players, pass a competition") rather than for a log.
    """


@dataclass
class ToolContext:
    """Everything a tool needs, injected rather than imported.

    `read_conn` is `football_ro` and runs the generated SQL. `catalog_conn`
    is an optional owner connection, used only to describe the schema for
    the prompt if given. Day 19 (D-044) measured that `football_ro` can
    describe the schema too, so `run_sql_query` falls back to `read_conn`
    when `catalog_conn` is absent - every production caller (the API,
    `scripts/agent.py`, `agent_smoke.py`, `eval_agent.py`, `ask.py`) now
    leaves it unset. `tests/test_agent_tools_db.py`'s `ctx` fixture still
    wires one in on purpose, to keep the fallback path under test.
    """

    read_conn: psycopg.Connection
    season: str
    config: AgentConfig = field(default_factory=load_agent_config)
    catalog_conn: psycopg.Connection | None = None
    embed_fn: EmbedFn | None = None
    rerank_fn: RerankFn | None = None
    rag_config: RagConfig | None = None
    sql_client: generate.LLMClient | None = None
    # Where `make_chart` writes its PNGs. Injected so a test does not litter
    # the repository, and so a deployment can point it at a served directory.
    chart_dir: Path | None = None


# --------------------------------------------------------------------------
# Argument schemas
# --------------------------------------------------------------------------
#
# Flat types only: no `str | None`, no nested models, no enums-by-union. Those
# become `anyOf` / `$defs` in JSON schema, and provider function-calling
# dialects accept a narrower subset than JSON schema allows - a rejected tool
# schema fails the whole call, not just that argument. Absence is expressed as
# an empty string or a zero, each documented in its own description, and the
# handler fills in the config default.


class SqlQueryArgs(BaseModel):
    question: str = Field(
        description=(
            "A single factual question about the 2025/26 season, in the user's own "
            "wording. It is translated into one guarded read-only SELECT. Use this "
            "for counts, totals, rankings and any 'who/how many' question across "
            "players, teams or matches."
        )
    )


class PlayerProfileArgs(BaseModel):
    player: str = Field(
        description="Player name as written in the question, or a numeric player_id."
    )
    comp: str = Field(
        default="",
        description=(
            "Competition, only needed when the name is ambiguous across leagues: "
            "eng, esp or ita (or 'Premier League', 'La Liga', 'Serie A'). "
            "Empty means 'any league'."
        ),
    )
    categories: str = Field(
        default="",
        description=(
            "Comma-separated metric categories to return, e.g. 'shooting,passing'. "
            "Empty returns every category. Narrow it when the question is about one "
            "part of a player's game."
        ),
    )


class SimilarPlayersArgs(BaseModel):
    player: str = Field(
        description="Player name as written in the question, or a numeric player_id."
    )
    comp: str = Field(
        default="",
        description="Competition, only needed to disambiguate the name. Empty means 'any league'.",
    )
    n: int = Field(
        default=0,
        description="How many neighbours to return. 0 uses the configured default.",
    )


class XgAnalysisArgs(BaseModel):
    player: str = Field(
        description="Player name as written in the question, or a numeric player_id."
    )
    comp: str = Field(
        default="",
        description="Competition, only needed to disambiguate the name. Empty means 'any league'.",
    )


class MakeChartArgs(BaseModel):
    player: str = Field(
        description="Player name as written in the question, or a numeric player_id."
    )
    chart: str = Field(
        default="shotmap",
        description=(
            "Which chart to draw: 'shotmap' for every shot on the attacking half with "
            "marker size by xG, or 'radar' for percentile scores across the player's "
            "position-relevant metric categories."
        ),
    )
    comp: str = Field(
        default="",
        description="Competition, only needed to disambiguate the name. Empty means 'any league'.",
    )


class MethodologySearchArgs(BaseModel):
    query: str = Field(
        description=(
            "A question about how this project defines or computes something - a "
            "metric definition, a percentile rule, a data limitation, what the "
            "project does not have. Returns cited passages from kb/, or abstains."
        )
    )


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    """JSON schema for a tool's arguments, stripped to the common subset.

    `title` is dropped everywhere: Pydantic adds one per model and per field,
    and some providers reject unknown keywords instead of ignoring them.
    """
    raw = model.model_json_schema()

    def prune(node: Any) -> Any:
        if isinstance(node, dict):
            return {k: prune(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [prune(v) for v in node]
        return node

    pruned = prune(raw)
    pruned.setdefault("type", "object")
    return pruned


# --------------------------------------------------------------------------
# Player resolution
# --------------------------------------------------------------------------

_RESOLVE_LIMIT = 6

_PLAYER_SQL = """
    select player_id, player, teams, comp, season, position_group,
           minutes_played, matches
    from player_season
    where season = %(season)s
      and (%(comp)s::text is null or comp = %(comp)s)
      and ({match})
    order by minutes_played desc
    limit %(limit)s
"""


def _query_players(ctx: ToolContext, *, match: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    with ctx.read_conn.cursor(row_factory=dict_row) as cur:
        cur.execute(
            _PLAYER_SQL.format(match=match),
            {"season": ctx.season, "limit": _RESOLVE_LIMIT, **params},
        )
        return list(cur.fetchall())


def _describe(row: dict[str, Any]) -> str:
    return (
        f"{row['player']} (id {row['player_id']}, {row['teams']}, "
        f"{comp_name(row['comp'])}, {row['minutes_played']} min)"
    )


def resolve_player(ctx: ToolContext, raw: str, comp: str = "") -> dict[str, Any]:
    """Name to one `player_season` row, or a refusal that lists the candidates.

    Refusing beats choosing. A player can hold two rows in one season (a
    mid-season move between leagues - day 3 split the views over exactly this),
    and "Rodrigo" matches several people; resolving to the highest-minutes row
    would put the wrong player's numbers under the right player's name, which
    no later check would catch.
    """
    name = raw.strip()
    if not name:
        msg = "no player name was given"
        raise ToolError(msg)

    comp_code: str | None = None
    if comp.strip():
        try:
            comp_code = normalize_comp(comp)
        except UnknownCompetitionError as exc:
            raise ToolError(str(exc)) from exc

    if name.isdigit():
        rows = _query_players(
            ctx,
            match="player_id = %(player_id)s",
            params={"player_id": int(name), "comp": comp_code},
        )
        if not rows:
            where = f" in {comp_name(comp_code)}" if comp_code else ""
            msg = f"no player with id {name}{where} in {season_label(ctx.season)}"
            raise ToolError(msg)
    else:
        rows = _query_players(
            ctx,
            match="player ilike %(pattern)s",
            params={"pattern": f"%{name}%", "comp": comp_code},
        )
        if not rows:
            where = f" in {comp_name(comp_code)}" if comp_code else ""
            msg = (
                f"no player matching {name!r}{where} in {season_label(ctx.season)}. "
                "Names are spelled as OpenPlay spells them; try a surname alone."
            )
            raise ToolError(msg)
        # An exact full-name match wins over substring matches: "Rodri" should
        # not be ambiguous just because "Rodrigo" also exists.
        exact = [row for row in rows if row["player"].casefold() == name.casefold()]
        if exact:
            rows = exact

    if len({(row["player_id"], row["comp"]) for row in rows}) > 1:
        candidates = "; ".join(_describe(row) for row in rows)
        msg = (
            f"{name!r} matches more than one player-season: {candidates}. "
            "Call again with the full name, or with comp set."
        )
        raise ToolError(msg)
    return rows[0]


# --------------------------------------------------------------------------
# Handlers
# --------------------------------------------------------------------------


def _jsonable(value: Any) -> Any:
    """Encode what psycopg hands back without turning numbers into strings.

    Postgres `numeric` arrives as `Decimal`, which `json.dumps` cannot
    serialise. Falling back to `str` was the first thing tried and it is
    wrong in a way no exception reports: `minutes_played` reached the model
    as `"909"`, so every count it was given to reason over was a string. The
    model would still quote it, which is exactly why nothing would have
    failed loudly.
    """
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, datetime | date):
        return value.isoformat()
    # numpy scalars: `.item()` gives the plain Python number.
    if hasattr(value, "item") and not isinstance(value, str | bytes):
        return value.item()
    return str(value)


def _dump(payload: dict[str, Any], limit: int) -> str:
    """Compact JSON, truncated loudly if it does not fit the budget."""
    text = json.dumps(payload, ensure_ascii=False, default=_jsonable)
    if len(text) <= limit:
        return text
    omitted = len(text) - limit
    return f"{text[:limit]}\n[truncated: {omitted} characters omitted - narrow the request]"


def _identity(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "player_id": row["player_id"],
        "player": row["player"],
        "teams": row["teams"],
        "comp": comp_name(row["comp"]),
        "season": season_label(row["season"]),
        "position_group": row["position_group"],
        "minutes_played": row["minutes_played"],
        "matches": row["matches"],
    }


def run_sql_query(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Day 5's text-to-SQL, with day 6's failure signals preserved."""
    parsed = SqlQueryArgs.model_validate(args)
    row_limit = ctx.config.max_sql_rows
    try:
        result, rows, columns = generate.run(
            parsed.question,
            read_conn=ctx.read_conn,
            describe_conn=ctx.catalog_conn or ctx.read_conn,
            client=ctx.sql_client,
            max_rows=row_limit,
        )
    except generate.QuotaExhausted:
        # Not turned into a ToolError: every later call in this run would fail
        # the same way, so the loop has to be able to stop rather than record
        # N identical refusals (day 6).
        raise
    except psycopg.Error as exc:
        msg = f"the generated SQL passed the guard but Postgres refused it: {exc}"
        raise ToolError(msg) from exc

    if not result.ok or result.sql is None:
        reason = result.error or "no query was produced"
        # An empty `attempts` list means no answer ever arrived from the
        # provider - an infrastructure failure, not a bad question (day 6).
        if not result.attempts:
            msg = f"the model call failed before any SQL was produced: {reason}"
            raise ToolError(msg)
        msg = f"no usable SQL for that question: {reason}"
        raise ToolError(msg)

    return _dump(
        {
            "sql": result.sql,
            "columns": columns or [],
            "rows": [list(row) for row in (rows or [])],
            "row_count": len(rows or []),
            "row_limit": row_limit,
            "repairs_used": result.repairs_used,
            "data_attribution": "openplay (Noah Bair)",
        },
        ctx.config.max_tool_chars,
    )


def run_player_profile(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Day 7's profile, flattened to the fields a report has to quote."""
    parsed = PlayerProfileArgs.model_validate(args)
    row = resolve_player(ctx, parsed.player, parsed.comp)
    try:
        profile = player_profile(ctx.read_conn, row["player_id"], row["comp"], row["season"])
    except PlayerNotFoundError as exc:
        raise ToolError(str(exc)) from exc

    wanted = {part.strip().casefold() for part in parsed.categories.split(",") if part.strip()}
    available = {category.category.casefold(): category.category for category in profile.categories}
    unknown = sorted(wanted - available.keys())
    if unknown:
        msg = (
            f"unknown metric categories {unknown}; available: {sorted(available.values())}. "
            "Leave the argument empty to get every category."
        )
        raise ToolError(msg)

    categories = [
        {
            "category": category.category,
            "score_percentile": category.score,
            "metrics": [
                {
                    "key": metric.key,
                    "label": metric.label,
                    "value": metric.value,
                    "unit": metric.unit,
                    "higher_is_better": metric.higher_is_better,
                    "percentile": metric.percentile,
                    "comparison_scope": metric.comparison_scope,
                    "comparison_group_size": metric.comparison_group_size,
                    "possession_adjusted_value": metric.possession_adjusted_value,
                }
                for metric in category.metrics
            ],
        }
        for category in profile.categories
        if not wanted or category.category.casefold() in wanted
    ]

    return _dump(
        {
            **_identity(row),
            "position_source": profile.position_source,
            "position_share": profile.position_share,
            "min_minutes_threshold": profile.min_minutes_threshold,
            "sample_warning": profile.sample_warning,
            "avg_opponent_possession_pct": profile.avg_opponent_possession_pct,
            "possession_adjustment_note": profile.possession_adjustment_note,
            "percentile_note": (
                "A percentile of 100 is always the best in the comparison group, "
                "including for metrics where a lower raw value is better."
            ),
            "categories": categories,
            "data_attribution": profile.data_attribution,
        },
        ctx.config.max_tool_chars,
    )


def run_similar_players(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Day 8's neighbours, with the mandatory note attached to the result."""
    parsed = SimilarPlayersArgs.model_validate(args)
    row = resolve_player(ctx, parsed.player, parsed.comp)
    n = parsed.n if parsed.n > 0 else ctx.config.similar_default_n
    try:
        result = similar_players(
            ctx.read_conn,
            row["player_id"],
            row["comp"],
            row["season"],
            n=n,
            weighting=ctx.config.similar_weighting,
        )
    except PlayerNotFoundError as exc:
        raise ToolError(str(exc)) from exc
    except PlayerNotQualifiedError as exc:
        # The player is real and has a profile. What cannot be done is rank
        # similarity on a sample that small, and the user has to be told that
        # rather than handed a list.
        raise ToolError(str(exc)) from exc
    except StaleVectorsError as exc:
        msg = f"{exc}. This is an operator action, not something to retry."
        raise ToolError(msg) from exc

    return _dump(
        {
            "query_player": _identity(row),
            "weighting": result.weighting,
            "comparison_pool_size": result.comparison_pool_size,
            "min_minutes_threshold": result.min_minutes_threshold,
            "imputed_dimensions": result.imputed_dimensions,
            "metric_keys": result.metric_keys,
            "similarity_note": result.similarity_note,
            "results": [
                {
                    "player_id": hit.player_id,
                    "player": hit.player,
                    "teams": hit.teams,
                    "comp": comp_name(hit.comp),
                    "position_group": hit.position_group,
                    "minutes_played": hit.minutes_played,
                    "similarity": hit.similarity,
                    "imputed_dimensions": hit.imputed_dimensions,
                }
                for hit in result.results
            ],
            "data_attribution": result.data_attribution,
        },
        ctx.config.max_tool_chars,
    )


def run_xg_analysis(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Day 15's shot-level reading, minus the shot list.

    The individual shots are deliberately not returned. A hundred and
    twenty-two rows of coordinates would eat the whole character budget and
    the model has nothing to do with them - they exist for the shot map. What
    it gets instead is the thing it cannot compute: the simulated
    distribution, so "he outscored his xG" can be stated with the probability
    attached rather than as a finishing verdict.
    """
    parsed = XgAnalysisArgs.model_validate(args)
    row = resolve_player(ctx, parsed.player, parsed.comp)
    try:
        analysis = xg_analysis(ctx.read_conn, row["player_id"], row["comp"], row["season"])
    except XgPlayerNotFoundError as exc:
        raise ToolError(str(exc)) from exc

    simulation = (
        analysis.simulation.model_dump(exclude={"independence_note"})
        if analysis.simulation is not None
        else None
    )
    return _dump(
        {
            **_identity(row),
            "totals": analysis.totals.model_dump(),
            "simulation": simulation,
            "simulation_unavailable_reason": analysis.simulation_unavailable_reason,
            "simulation_note": (
                "mean_goals is the average of simulated seasons and matches xg_total by "
                "construction; prob_at_least_actual is how often a season of these chances "
                "produces at least the goals this player actually scored. A high G - xG with "
                "a large prob_at_least_actual is ordinary variation, not finishing skill."
            ),
            "reconciliation": analysis.reconciliation.model_dump(),
            "regression_note": analysis.regression_note,
            "limitations": analysis.limitations,
            "data_attribution": analysis.data_attribution,
        },
        ctx.config.max_tool_chars,
    )


# Charts the model may ask for. A dict rather than an `if` chain so the
# refusal can list what exists: a model that asks for 'heatmap' has to learn
# the vocabulary from the error, not guess again.
CHARTS = ("shotmap", "radar")


def run_make_chart(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Render one chart to a PNG and hand back the path.

    The file, not the image, is the result. Nothing in this loop can carry
    pixels to the model, and a tool that pretended to would be describing a
    picture it never saw - so the chart is written where the UI and the user
    can open it, and the text result says what is in it.
    """
    parsed = MakeChartArgs.model_validate(args)
    chart = parsed.chart.strip().casefold() or "shotmap"
    if chart not in CHARTS:
        msg = f"unknown chart {parsed.chart!r}; available: {list(CHARTS)}"
        raise ToolError(msg)

    row = resolve_player(ctx, parsed.player, parsed.comp)
    chart_dir = ctx.chart_dir or DEFAULT_CHART_DIR
    chart_dir.mkdir(parents=True, exist_ok=True)
    slug = "".join(c if c.isalnum() else "-" for c in row["player"].casefold()).strip("-")
    path = chart_dir / f"{slug}-{row['comp']}-{row['season']}-{chart}.png"

    # Imported here, not at module scope: matplotlib and mplsoccer cost about
    # a second to import and the other three tools never need them.
    import matplotlib.pyplot as plt

    from football_ai.scouting.radar import plot_radar
    from football_ai.scouting.shotmap import plot_shotmap

    try:
        if chart == "shotmap":
            analysis = xg_analysis(ctx.read_conn, row["player_id"], row["comp"], row["season"])
            figure = plot_shotmap(analysis)
            described = (
                f"{analysis.totals.non_penalty_shots} non-penalty shots, "
                f"{analysis.totals.npxg:.2f} npxG, {analysis.totals.non_penalty_goals} goals; "
                "marker size is xG, filled markers are goals, the goal is at the top"
            )
        else:
            profile = player_profile(ctx.read_conn, row["player_id"], row["comp"], row["season"])
            figure = plot_radar(profile)
            described = "percentile score per category: " + ", ".join(profile.radar_categories)
    except (PlayerNotFoundError, XgPlayerNotFoundError) as exc:
        raise ToolError(str(exc)) from exc

    figure.savefig(path, dpi=140, bbox_inches="tight")
    # Closed explicitly: the loop may draw several charts in one run and
    # pyplot keeps every unclosed figure alive for the life of the process.
    plt.close(figure)

    return _dump(
        {
            **_identity(row),
            "chart": chart,
            "path": str(path),
            "shows": described,
            "data_attribution": "openplay (Noah Bair)",
            "note": (
                "The image is a file on disk; it is not visible in this conversation. "
                "Tell the user the path and describe the chart from the numbers above."
            ),
        },
        ctx.config.max_tool_chars,
    )


def run_methodology_search(ctx: ToolContext, args: dict[str, Any]) -> str:
    """Day 10's retrieval. Abstention is a result, not an error.

    This is the tool day 12 left unfinished. The reranker cannot separate
    "the corpus documents that this does not exist" from "the corpus never
    mentions this": refusal scores (0.0008-0.9998) and trap scores
    (0.0017-0.0631) overlap, so no threshold passes all eleven cited
    refusals while rejecting all four traps (D-037). The passages are
    returned here and the distinction is made by the step that reads them -
    which is why the system prompt spends a paragraph on it.
    """
    parsed = MethodologySearchArgs.model_validate(args)
    if ctx.embed_fn is None:
        msg = "the embedding model is not available in this context"
        raise ToolError(msg)

    result = methodology_search(
        ctx.read_conn,
        parsed.query,
        embed_fn=ctx.embed_fn,
        rerank_fn=ctx.rerank_fn,
        mode=ctx.config.methodology_mode,
        config=ctx.rag_config,
    )
    return _dump(
        {
            "query": result.query,
            "mode": result.mode,
            "abstained": result.abstained,
            "abstain_reason": result.abstain_reason,
            "passages": [
                {
                    "source": passage.source,
                    "title": passage.title,
                    "topic": passage.topic,
                    "content": passage.content,
                }
                for passage in result.passages
            ],
        },
        ctx.config.max_tool_chars,
    )


# --------------------------------------------------------------------------
# Registry
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    args_model: type[BaseModel]
    handler: Callable[[ToolContext, dict[str, Any]], str]

    def schema(self) -> dict[str, Any]:
        """The provider-facing function declaration."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": _schema(self.args_model),
            },
        }


# Day 15 filled the two slots day 13 left open, by appending here and
# changing nothing else. `make_chart` is the only tool whose result is not
# the answer: it is a path, and the model has to say so.
TOOLS: tuple[ToolSpec, ...] = (
    ToolSpec(
        name="sql_query",
        description=(
            "Ask the database a factual question in natural language. Returns the "
            "SELECT that was run and its rows. Use for counts, totals, leaderboards "
            "and anything involving teams, matches, shots or passes. Covers "
            "Premier League, La Liga and Serie A, season 2025/26 only."
        ),
        args_model=SqlQueryArgs,
        handler=run_sql_query,
    ),
    ToolSpec(
        name="player_profile",
        description=(
            "One player's per-90 metrics with percentiles against players in the "
            "same league and position group. Use whenever a question is about how "
            "good or what kind of player someone is. Returns the comparison group "
            "size and, below 900 minutes, a sample warning with null percentiles."
        ),
        args_model=PlayerProfileArgs,
        handler=run_player_profile,
    ),
    ToolSpec(
        name="similar_players",
        description=(
            "Players whose playing profile resembles a given player's, across all "
            "three leagues. Similarity is about style, not quality. Needs 900+ "
            "minutes; refuses below that."
        ),
        args_model=SimilarPlayersArgs,
        handler=run_similar_players,
    ),
    ToolSpec(
        name="xg_analysis",
        description=(
            "Shot-level xG reading for one player-season: non-penalty shots, npxG, "
            "npxG per shot, G - xG, and a Monte Carlo of the season that says how "
            "often these chances produce the goals he actually scored. Use whenever "
            "a question is about finishing, over- or under-performance, or whether a "
            "goal tally is sustainable. Penalties are excluded from every npxG figure."
        ),
        args_model=XgAnalysisArgs,
        handler=run_xg_analysis,
    ),
    ToolSpec(
        name="make_chart",
        description=(
            "Draw a shot map or a percentile radar for one player and save it as a "
            "PNG. Returns the file path, not the image: you cannot see the result, so "
            "describe the chart from the numbers the other tools give you and tell the "
            "user where the file is. Use only when a chart was asked for."
        ),
        args_model=MakeChartArgs,
        handler=run_make_chart,
    ),
    ToolSpec(
        name="methodology_search",
        description=(
            "Search the project's own documentation: metric definitions, formulas, "
            "percentile and comparison-group rules, data limitations, and what this "
            "project explicitly does not have. Use before explaining what a number "
            "means, and whenever asked whether something is supported."
        ),
        args_model=MethodologySearchArgs,
        handler=run_methodology_search,
    ),
)

REGISTRY: dict[str, ToolSpec] = {spec.name: spec for spec in TOOLS}


def tool_schemas() -> list[dict[str, Any]]:
    return [spec.schema() for spec in TOOLS]


def call_tool(ctx: ToolContext, name: str, args: dict[str, Any]) -> str:
    spec = REGISTRY.get(name)
    if spec is None:
        msg = f"unknown tool {name!r}; available: {sorted(REGISTRY)}"
        raise ToolError(msg)
    return spec.handler(ctx, args)
