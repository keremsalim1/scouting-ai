"""The tool layer's provider-facing contract and its cost bounds.

The handlers themselves need a loaded database and live in
`test_agent_tools_db.py`. What is checked here is everything that has to hold
before a question is ever asked: the declared schemas, the registry, and the
truncation budget.
"""

from __future__ import annotations

import json

import pytest

from football_ai.agents import tools as tool_layer
from football_ai.agents.config import AgentConfig
from football_ai.agents.tools import REGISTRY, ToolContext, ToolError, _dump, _schema, tool_schemas


def config(**overrides: object) -> AgentConfig:
    base = {
        "version": 1,
        "max_steps": 6,
        "max_calls_per_step": 4,
        "similar_default_n": 10,
        "similar_weighting": "role",
        "methodology_mode": "hybrid_rerank",
        "max_sql_rows": 20,
        "max_tool_chars": 12000,
    }
    return AgentConfig(**{**base, **overrides})  # type: ignore[arg-type]


def test_all_six_tools_are_registered() -> None:
    # Day 13 shipped four and left the registry open; day 15 appended the
    # last two. They were absent rather than stubbed in between, because a
    # registered tool that raises "not built yet" is a tool the model will
    # choose and a user will wait for.
    assert sorted(REGISTRY) == [
        "make_chart",
        "methodology_search",
        "player_profile",
        "similar_players",
        "sql_query",
        "xg_analysis",
    ]


def test_schemas_stay_inside_the_dialect_providers_implement() -> None:
    """Flat types only, and every argument documented.

    A rejected tool schema fails the whole call rather than one argument, and
    the failure message names the provider, not the field - so the constraint
    is asserted here instead of being discovered mid-run.
    """
    for schema in tool_schemas():
        function = schema["function"]
        assert schema["type"] == "function"
        assert function["description"].strip()
        parameters = function["parameters"]
        assert parameters["type"] == "object"
        assert "$defs" not in parameters
        for name, spec in parameters["properties"].items():
            assert "anyOf" not in spec, f"{function['name']}.{name} is a union"
            assert spec["type"] in {"string", "integer", "number", "boolean"}
            assert spec.get("description", "").strip(), f"{function['name']}.{name} undocumented"
        # `title` is Pydantic's, not the provider's; some reject unknown keys.
        assert "title" not in json.dumps(parameters)


def test_every_tool_has_exactly_one_required_argument() -> None:
    """Optional arguments carry config defaults instead of being required.

    An argument the schema does not demand is an argument the model cannot
    get wrong, and `n` or `weighting` guessed by a model is a silently
    different measurement.
    """
    required = {
        schema["function"]["name"]: schema["function"]["parameters"].get("required", [])
        for schema in tool_schemas()
    }
    assert required == {
        "sql_query": ["question"],
        "player_profile": ["player"],
        "similar_players": ["player"],
        "xg_analysis": ["player"],
        # `chart` has a default rather than being required: a model that must
        # name the chart will name one that does not exist.
        "make_chart": ["player"],
        "methodology_search": ["query"],
    }


def test_schema_pruning_removes_titles_recursively() -> None:
    from pydantic import BaseModel, Field

    class Nested(BaseModel):
        value: str = Field(description="d")

    pruned = _schema(Nested)
    assert "title" not in pruned
    assert "title" not in pruned["properties"]["value"]


def test_dump_truncates_loudly() -> None:
    """Silent truncation is the failure mode here, not size.

    A metric table cut in half still reads like a whole one, so the budget
    overrun is announced in the text the model receives.
    """
    text = _dump({"rows": ["x" * 500]}, limit=100)
    assert len(text) > 100  # the marker is appended beyond the budget
    assert text.startswith('{"rows"')
    assert "truncated" in text
    assert "characters omitted" in text


def test_dump_leaves_results_within_budget_alone() -> None:
    payload = {"player": "Düşük Dakika", "value": 1.5}
    text = _dump(payload, limit=12000)
    assert json.loads(text) == payload
    # Turkish characters must survive: the answer quotes player names back.
    assert "Düşük" in text


def test_numbers_stay_numbers_through_the_encoder() -> None:
    """Postgres `numeric` must not reach the model as a string.

    Found by the db tests: `minutes_played` is `numeric`, arrives as
    `Decimal`, and the first encoder's `default=str` turned every count into
    `"909"`. Nothing failed - the model quotes a string just as happily -
    which is why this has a test of its own.
    """
    from datetime import UTC, datetime
    from decimal import Decimal

    payload = json.loads(
        _dump(
            {
                "minutes_played": Decimal("909"),
                "npxg_per_90": Decimal("0.325"),
                "generated_at": datetime(2026, 12, 7, tzinfo=UTC),
            },
            limit=12000,
        )
    )
    assert payload["minutes_played"] == 909
    assert isinstance(payload["minutes_played"], int)
    assert payload["npxg_per_90"] == pytest.approx(0.325)
    assert payload["generated_at"].startswith("2026-12-07")


def test_unknown_tool_is_refused_with_the_available_names() -> None:
    ctx = ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]
    with pytest.raises(ToolError, match="unknown tool"):
        tool_layer.call_tool(ctx, "heatmap", {})


def test_an_unknown_chart_is_refused_with_the_vocabulary() -> None:
    # Refusing without listing what exists makes the model guess a second
    # time, and a second guess costs a whole step of the six-step budget.
    ctx = ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]
    with pytest.raises(ToolError, match=r"unknown chart 'heatmap'.*shotmap"):
        tool_layer.call_tool(ctx, "make_chart", {"player": "Rodri", "chart": "heatmap"})


def test_methodology_search_without_an_embedder_refuses_rather_than_crashing() -> None:
    ctx = ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]
    with pytest.raises(ToolError, match="embedding model is not available"):
        tool_layer.call_tool(ctx, "methodology_search", {"query": "per-90 nasıl hesaplanır?"})


def test_a_blank_player_name_is_refused_before_any_query() -> None:
    ctx = ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]
    with pytest.raises(ToolError, match="no player name"):
        tool_layer.resolve_player(ctx, "   ")


def test_an_unknown_competition_is_refused_at_the_tool_boundary() -> None:
    """Day 12's lesson, one layer down.

    `comp = 'Bundesliga'` matches no rows rather than failing, and a 404 for a
    player who exists is the silent wrong answer this project is built to
    avoid (D-024). The refusal happens before the query runs.
    """
    ctx = ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]
    with pytest.raises(ToolError, match="Bundesliga"):
        tool_layer.resolve_player(ctx, "Someone", "Bundesliga")
