"""The loop's branching, driven by a scripted client - no provider, no cost.

Every branch the graph can take is reachable from here: a one-shot answer, a
tool round followed by an answer, a refused tool, invalid arguments, the
per-round call cap, the step limit, a provider failure, and a run that stops
because the model asked for nothing at all. These are the behaviours that
have to hold whatever the model does, so they are tested where a model cannot
make them flaky.
"""

from __future__ import annotations

import pytest

from football_ai.agents.config import AgentConfig
from football_ai.agents.graph import run_agent, trace_lines
from football_ai.agents.llm import AssistantTurn, ToolCall
from football_ai.agents.tools import ToolContext, ToolError
from football_ai.sql_agent.generate import QuotaExhausted


def config(**overrides: object) -> AgentConfig:
    base = {
        "version": 1,
        "max_steps": 2,
        "max_calls_per_step": 2,
        "similar_default_n": 10,
        "similar_weighting": "role",
        "methodology_mode": "hybrid_rerank",
        "max_sql_rows": 20,
        "max_tool_chars": 12000,
    }
    return AgentConfig(**{**base, **overrides})  # type: ignore[arg-type]


class ScriptedClient:
    """Returns the prepared turns in order, recording what it was sent."""

    def __init__(self, turns: list[AssistantTurn], model: str = "test/model") -> None:
        self.turns = list(turns)
        self.model = model
        self.seen: list[list[dict]] = []
        # Cumulative, like the real client: `_record_usage` adds to these on
        # every call and one client is shared across a whole suite.
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.dropped_parameters: list[str] = []

    def complete(self, messages, tools):
        self.seen.append(list(messages))
        self.tools = tools
        self.prompt_tokens += 7
        self.completion_tokens += 11
        if not self.turns:
            msg = "the script ran out of turns"
            raise AssertionError(msg)
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        return turn


class RaisingClient:
    model = "test/model"

    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def complete(self, messages, tools):
        raise self.exc


def answer(text: str) -> AssistantTurn:
    return AssistantTurn(content=text)


def wants(name: str, arguments: dict | None = None, call_id: str = "c1") -> AssistantTurn:
    return AssistantTurn(
        content="",
        tool_calls=(ToolCall(id=call_id, name=name, arguments=arguments or {}),),
    )


@pytest.fixture
def ctx() -> ToolContext:
    # No connection: these tests never reach a tool that needs one, because
    # the tool layer is faked per test. A real connection here would make the
    # loop's tests depend on a database being up.
    return ToolContext(read_conn=None, season="2526", config=config())  # type: ignore[arg-type]


def test_answer_without_tools(ctx: ToolContext) -> None:
    run = run_agent(
        "kaç gol?", ctx=ctx, client=ScriptedClient([answer("12 gol.")]), config=config()
    )
    assert run.status == "answered"
    assert run.answer == "12 gol."
    assert run.tool_calls == []
    assert run.steps_used == 0
    assert run.model == "test/model"


def test_tool_round_then_answer(ctx: ToolContext, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "football_ai.agents.tools.call_tool", lambda _ctx, _name, _args: '{"rows": [[3]]}'
    )
    client = ScriptedClient([wants("sql_query", {"question": "q"}), answer("3 gol.")])
    run = run_agent("kaç gol?", ctx=ctx, client=client, config=config())

    assert run.status == "answered"
    assert run.steps_used == 1
    assert [record.name for record in run.tool_calls] == ["sql_query"]
    assert run.tool_calls[0].ok
    assert run.tool_calls[0].result == '{"rows": [[3]]}'
    # The second turn must see the tool result, otherwise the model is being
    # asked to answer from nothing and will answer anyway.
    second = client.seen[1]
    assert second[-1]["role"] == "tool"
    assert second[-1]["tool_call_id"] == "c1"


def test_tool_refusal_reaches_the_model(ctx: ToolContext, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_ctx, _name, _args):
        raise ToolError("below the 900-minute threshold")

    monkeypatch.setattr("football_ai.agents.tools.call_tool", refuse)
    client = ScriptedClient([wants("similar_players", {"player": "X"}), answer("Yetersiz dakika.")])
    run = run_agent("benzerleri?", ctx=ctx, client=client, config=config())

    assert run.status == "answered"
    record = run.tool_calls[0]
    assert not record.ok
    assert record.error == "below the 900-minute threshold"
    assert record.result is None
    # A refusal the model cannot read is a refusal it will answer around.
    assert "below the 900-minute threshold" in client.seen[1][-1]["content"]


def test_unexpected_tool_fault_is_recorded_not_raised(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(_ctx, _name, _args):
        raise ZeroDivisionError("denominator was zero")

    monkeypatch.setattr("football_ai.agents.tools.call_tool", explode)
    client = ScriptedClient([wants("player_profile", {"player": "X"}), answer("Hata oldu.")])
    run = run_agent("profil?", ctx=ctx, client=client, config=config())

    assert run.status == "answered"
    assert run.tool_calls[0].error == "ZeroDivisionError: denominator was zero"


def test_invalid_arguments_are_reported_without_calling_the_tool(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        "football_ai.agents.tools.call_tool",
        lambda _ctx, name, _args: calls.append(name) or "{}",
    )
    bad = AssistantTurn(
        content="",
        tool_calls=(
            ToolCall(
                id="c1",
                name="sql_query",
                arguments={},
                raw_arguments="{question:",
                parse_error="arguments were not valid JSON",
            ),
        ),
    )
    run = run_agent("q", ctx=ctx, client=ScriptedClient([bad, answer("tekrar")]), config=config())

    assert calls == []
    assert run.tool_calls[0].ok is False
    assert run.tool_calls[0].error == "arguments were not valid JSON"


def test_step_limit_halts_with_the_evidence_collected(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("football_ai.agents.tools.call_tool", lambda *_: "{}")
    # A model that never stops asking. The budget is two rounds, so the third
    # request is where it is cut off.
    client = ScriptedClient([wants("sql_query", {"question": f"q{i}"}) for i in range(5)])
    run = run_agent("q", ctx=ctx, client=client, config=config(max_steps=2))

    assert run.status == "step_limit"
    assert run.answer is None
    assert "budget of 2 tool rounds" in (run.error or "")
    assert run.steps_used == 2
    assert run.max_steps == 2
    # The halt is controlled, not a crash: what was gathered comes back.
    assert len(run.tool_calls) == 2


def test_calls_per_step_cap_runs_the_first_and_says_so(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "football_ai.agents.tools.call_tool", lambda _ctx, name, _args: f"{name}-ok"
    )
    turn = AssistantTurn(
        content="",
        tool_calls=tuple(
            ToolCall(id=f"c{i}", name="sql_query", arguments={"question": str(i)}) for i in range(4)
        ),
    )
    client = ScriptedClient([turn, answer("bitti")])
    run = run_agent("q", ctx=ctx, client=client, config=config(max_calls_per_step=2))

    assert len(run.tool_calls) == 2
    # Counted as one round even though two tools ran.
    assert run.steps_used == 1
    notice = client.seen[1][-1]
    assert notice["role"] == "user"
    assert "2 further tool call(s)" in notice["content"]


def test_provider_failure_is_a_failed_run_not_an_exception(ctx: ToolContext) -> None:
    run = run_agent(
        "q", ctx=ctx, client=RaisingClient(RuntimeError("503 overloaded")), config=config()
    )
    assert run.status == "failed"
    assert run.answer is None
    assert "503 overloaded" in (run.error or "")


def test_quota_exhaustion_stops_the_run(ctx: ToolContext) -> None:
    # Not converted into a result: every later question in a benchmark would
    # fail identically, so the caller has to be able to stop (day 6).
    with pytest.raises(QuotaExhausted):
        run_agent(
            "q", ctx=ctx, client=RaisingClient(QuotaExhausted("per day limit")), config=config()
        )


def test_empty_content_without_tools_is_a_failure(ctx: ToolContext) -> None:
    run = run_agent("q", ctx=ctx, client=ScriptedClient([answer("   ")]), config=config())
    assert run.status == "failed"
    assert "neither usable content nor a tool call" in (run.error or "")


def test_blank_question_is_refused_before_any_call(ctx: ToolContext) -> None:
    client = ScriptedClient([answer("never used")])
    with pytest.raises(ValueError, match="no question"):
        run_agent("   ", ctx=ctx, client=client, config=config())
    assert client.seen == []


def test_dropped_parameters_are_reported(ctx: ToolContext) -> None:
    """A refused parameter is reported; one that was never sent is not.

    The distinction matters for day 16: a run whose temperature was dropped
    is not comparable with one where it applied, but a run that never asked
    for `reasoning_effort` is perfectly comparable with another that did not.
    """
    client = ScriptedClient([answer("ok")])
    client.dropped_parameters = ["temperature"]
    run = run_agent("q", ctx=ctx, client=client, config=config())
    assert run.dropped_parameters == ["temperature"]

    quiet = ScriptedClient([answer("ok")])
    assert run_agent("q", ctx=ctx, client=quiet, config=config()).dropped_parameters == []


def test_usage_and_trace_are_carried_through(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("football_ai.agents.tools.call_tool", lambda *_: "{}")
    client = ScriptedClient([wants("player_profile", {"player": "X"}), answer("ok")])
    run = run_agent("q", ctx=ctx, client=client, config=config())

    # Two provider turns at 7 + 11 each.
    assert run.prompt_tokens == 14
    assert run.completion_tokens == 22
    assert run.elapsed_s >= 0
    assert run.tools_used == ["player_profile"]
    line = trace_lines(run)[0]
    assert "player_profile" in line
    assert "ok" in line


def test_each_run_reports_its_own_usage_not_the_shared_clients_total(
    ctx: ToolContext,
) -> None:
    # A suite shares one client on purpose, so that retries and dropped
    # parameters add up to the suite's real behaviour. Reading the cumulative
    # counter per run made day 16 sum 30 running totals into 2.4 M prompt
    # tokens while the last task's counter read 154 k - a triangular sum, and
    # a cost figure 15x too high. Day 15's smoke cost was wrong the same way.
    client = ScriptedClient([answer("bir"), answer("iki")])
    first = run_agent("q1", ctx=ctx, client=client, config=config())
    second = run_agent("q2", ctx=ctx, client=client, config=config())

    assert (first.prompt_tokens, first.completion_tokens) == (7, 11)
    assert (second.prompt_tokens, second.completion_tokens) == (7, 11)
    assert (client.prompt_tokens, client.completion_tokens) == (14, 22)


def test_the_system_prompt_is_sent_once_and_first(
    ctx: ToolContext, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("football_ai.agents.tools.call_tool", lambda *_: "{}")
    client = ScriptedClient([wants("sql_query", {"question": "q"}), answer("ok")])
    run_agent("soru", ctx=ctx, client=client, config=config())

    for transcript in client.seen:
        assert transcript[0]["role"] == "system"
        assert sum(1 for message in transcript if message["role"] == "system") == 1
        assert transcript[1] == {"role": "user", "content": "soru"}
