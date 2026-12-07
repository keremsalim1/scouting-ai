"""The tool-calling client: argument parsing, retries, and what it refuses.

No provider is contacted. `litellm.completion` is replaced, because what is
under test is this module's handling of what comes back - a malformed
argument string, a 503, a daily quota, a model that cannot call tools at all.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from football_ai.agents.llm import LiteLLMToolClient, _parse_arguments
from football_ai.sql_agent.generate import QuotaExhausted


class _Function:
    def __init__(self, name: str, arguments: str) -> None:
        self.name = name
        self.arguments = arguments


class _RawCall:
    def __init__(self, call_id: str | None, name: str, arguments: str) -> None:
        self.id = call_id
        self.function = _Function(name, arguments)


class _Message:
    def __init__(self, content: str | None, tool_calls: list[_RawCall] | None = None) -> None:
        self.content = content
        self.tool_calls = tool_calls

    def model_dump(self) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": self.content,
            "tool_calls": [
                {
                    "id": call.id,
                    "type": "function",
                    "function": {"name": call.function.name, "arguments": call.function.arguments},
                }
                for call in (self.tool_calls or [])
            ],
            "reasoning_content": "should be stripped",
        }


class _Usage:
    prompt_tokens = 120
    completion_tokens = 30


class _Response:
    def __init__(self, message: _Message) -> None:
        self.choices = [types.SimpleNamespace(message=message)]
        self.usage = _Usage()


@pytest.fixture
def fake_litellm(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    """A stand-in `litellm` module, installed for the duration of a test.

    The real client imports litellm inside `complete()` precisely so the
    package stays importable without it; that is what makes this swap
    possible.
    """
    module = types.ModuleType("litellm")
    module.suppress_debug_info = False
    module.calls = []

    def completion(**kwargs: Any) -> Any:
        module.calls.append(kwargs)
        outcome = module.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    module.completion = completion
    module.outcomes = []
    monkeypatch.setitem(sys.modules, "litellm", module)
    return module


def client(**kwargs: Any) -> LiteLLMToolClient:
    defaults = {"model": "test/model", "temperature": 0.0, "reasoning_effort": "", "max_retries": 2}
    instance = LiteLLMToolClient(**{**defaults, **kwargs})
    instance._sleep = lambda _seconds: None  # type: ignore[method-assign]
    return instance


def test_parse_arguments_handles_the_three_shapes_a_model_sends() -> None:
    assert _parse_arguments('{"a": 1}') == ({"a": 1}, None)
    assert _parse_arguments("") == ({}, None)
    parsed, error = _parse_arguments("{not json")
    assert parsed == {}
    assert "not valid JSON" in (error or "")
    # A bare list is valid JSON and still unusable as keyword arguments.
    parsed, error = _parse_arguments("[1, 2]")
    assert parsed == {}
    assert "must be a JSON object" in (error or "")


def test_tool_calls_are_parsed_with_usage_recorded(fake_litellm: types.ModuleType) -> None:
    fake_litellm.outcomes = [
        _Response(_Message(None, [_RawCall("abc", "sql_query", '{"question": "kaç gol?"}')]))
    ]
    instance = client()
    turn = instance.complete([{"role": "user", "content": "q"}], [{"type": "function"}])

    assert turn.wants_tools
    call = turn.tool_calls[0]
    assert (call.id, call.name, call.arguments) == ("abc", "sql_query", {"question": "kaç gol?"})
    assert call.parse_error is None
    assert turn.content == ""
    assert (instance.prompt_tokens, instance.completion_tokens) == (120, 30)
    # The raw message is kept whole; trimming it for replay is the graph's
    # job (`_assistant_message`), so a provider field is still visible here.
    assert "reasoning_content" in turn.raw_message
    assert fake_litellm.calls[0]["tools"] == [{"type": "function"}]


def test_malformed_arguments_surface_as_a_parse_error(fake_litellm: types.ModuleType) -> None:
    fake_litellm.outcomes = [_Response(_Message(None, [_RawCall("c1", "sql_query", "{oops")]))]
    turn = client().complete([], [])
    assert turn.tool_calls[0].parse_error is not None
    assert turn.tool_calls[0].raw_arguments == "{oops"


def test_missing_call_id_is_synthesised(fake_litellm: types.ModuleType) -> None:
    # A tool result has to be paired with a call id. A provider that omits one
    # would otherwise produce a transcript the next turn cannot reference.
    fake_litellm.outcomes = [_Response(_Message(None, [_RawCall(None, "sql_query", "{}")]))]
    assert client().complete([], []).tool_calls[0].id == "call_0"


def test_transient_failures_are_retried(fake_litellm: types.ModuleType) -> None:
    fake_litellm.outcomes = [
        RuntimeError("503 service unavailable"),
        _Response(_Message("done")),
    ]
    instance = client()
    turn = instance.complete([], [])
    assert turn.content == "done"
    assert instance.retries_used == 1
    assert [outcome for _, outcome in instance.call_log] == ["RuntimeError", "ok"]


def test_permanent_failures_are_raised_at_once(fake_litellm: types.ModuleType) -> None:
    fake_litellm.outcomes = [RuntimeError("404 model not found")]
    instance = client()
    with pytest.raises(RuntimeError, match="404"):
        instance.complete([], [])
    assert instance.retries_used == 0


def test_daily_quota_becomes_quota_exhausted(fake_litellm: types.ModuleType) -> None:
    fake_litellm.outcomes = [RuntimeError("429 requests per day limit exceeded")]
    with pytest.raises(QuotaExhausted):
        client().complete([], [])


def test_rejected_parameter_is_dropped_remembered_and_reported(
    fake_litellm: types.ModuleType,
) -> None:
    fake_litellm.outcomes = [
        RuntimeError("temperature is not supported by this model"),
        _Response(_Message("ok")),
    ]
    instance = client(temperature=0.5)
    instance.complete([], [])
    assert instance.temperature_supported is False
    assert instance.dropped_parameters == ["temperature"]
    assert "temperature" not in fake_litellm.calls[1]


def test_unconfigured_reasoning_effort_is_not_reported_as_dropped(
    fake_litellm: types.ModuleType,
) -> None:
    fake_litellm.outcomes = [_Response(_Message("ok"))]
    instance = client(reasoning_effort="")
    instance.complete([], [])
    assert instance.reasoning_effort_supported is False
    assert instance.dropped_parameters == []
    assert "reasoning_effort" not in fake_litellm.calls[0]


def test_a_model_that_cannot_call_tools_fails_loudly(fake_litellm: types.ModuleType) -> None:
    """Not retried without tools.

    Answering with the tools dropped would mean answering from the model's own
    memory, which is the fabricated number this project forbids - and it would
    look like a perfectly normal answer.
    """
    fake_litellm.outcomes = [RuntimeError("tools are not supported for this model")]
    instance = client()
    with pytest.raises(RuntimeError, match="does not support tool calling"):
        instance.complete([], [])
    assert instance.tools_supported is False
