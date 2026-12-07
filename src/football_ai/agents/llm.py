"""A tool-calling LLM client, built on the same retry discipline as day 5.

Why native tool calling rather than asking for a JSON plan in the content:
the provider validates the arguments against the declared schema and returns
them as a structured object, so a malformed call is the provider's error
instead of this project's parser silently accepting `{"player": "null"}`. The
cost is that the tool schemas have to stay inside the dialect providers
actually implement - see `tools._schema`.

What is reused from `sql_agent.generate` rather than rewritten: the split
between a transient failure (503, per-minute 429, timeout - retried with
backoff), a permanent one (401, 404 - raised at once), and a daily quota
(raised as `QuotaExhausted`, because every later call in the run would fail
the same way). Two copies of that classification would drift, and the half
that drifted would be the one not under test.

Parameter rejection is handled the same way too: the parameter is dropped,
the drop is remembered on a flag, and the flag is reported. Day 6's rule -
a run whose temperature was quietly dropped is not comparable with one where
it applied - holds for day 16's agent benchmark as well.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Protocol

from football_ai.data.db import load_env
from football_ai.sql_agent.generate import (
    DEFAULT_MODEL,
    QuotaExhausted,
    is_daily_quota,
    is_transient,
    is_unsupported,
)


class ToolCallingUnsupported(RuntimeError):
    """The chosen model cannot call tools, so it must not be allowed to answer.

    Its own class because it is the one failure here that is neither the
    provider's fault nor the question's: it is a misconfigured model name, and
    the fix belongs to whoever set `AGENT_MODEL`. The API maps it to 503 for
    that reason, and the loop re-raises it rather than recording a failed run.
    """


@dataclass(frozen=True)
class ToolCall:
    """One requested tool invocation.

    `arguments` is the parsed object; `raw_arguments` is kept because a model
    occasionally emits invalid JSON and the loop has to report what it
    actually sent rather than an empty dict.
    """

    id: str
    name: str
    arguments: dict[str, Any]
    raw_arguments: str = ""
    parse_error: str | None = None


@dataclass(frozen=True)
class AssistantTurn:
    """What came back: prose, tool calls, or both."""

    content: str
    tool_calls: tuple[ToolCall, ...] = ()
    raw_message: dict[str, Any] = field(default_factory=dict)

    @property
    def wants_tools(self) -> bool:
        return bool(self.tool_calls)


class ToolCallingClient(Protocol):
    """Anything that can take a transcript plus tool schemas and answer.

    Narrow on purpose so the graph can be tested with a scripted fake: the
    loop's branching, its step limit and its transcript bookkeeping are
    provider-independent and must be testable without a network call.
    """

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantTurn: ...


def _parse_arguments(raw: str) -> tuple[dict[str, Any], str | None]:
    if not raw or not raw.strip():
        return {}, None
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {}, f"arguments were not valid JSON: {exc}"
    if not isinstance(parsed, dict):
        return {}, f"arguments must be a JSON object, got {type(parsed).__name__}"
    return parsed, None


class LiteLLMToolClient:
    """Provider-agnostic tool calling. The model prefix picks the provider."""

    def __init__(
        self,
        model: str | None = None,
        temperature: float | None = None,
        timeout_s: float | None = None,
        reasoning_effort: str | None = None,
        max_retries: int | None = None,
    ) -> None:
        load_env()
        self.model = (
            model or os.environ.get("AGENT_MODEL") or os.environ.get("LLM_MODEL", DEFAULT_MODEL)
        )
        self.temperature = (
            temperature
            if temperature is not None
            else float(os.environ.get("LLM_TEMPERATURE", "0"))
        )
        self.timeout_s = (
            timeout_s if timeout_s is not None else float(os.environ.get("AGENT_TIMEOUT_S", "60"))
        )
        # Default differs from day 5's text-to-SQL on purpose. There the
        # schema, the literals and the examples are all in the prompt and
        # there is little to work out; here the model has to decide which of
        # four tools answers the question and whether the passages it got back
        # actually support an answer. Day 16 measures tool choice, so this is
        # a starting point rather than a conclusion.
        self.reasoning_effort = (
            reasoning_effort
            if reasoning_effort is not None
            else os.environ.get("AGENT_REASONING_EFFORT", "low")
        ).strip()
        self.max_retries = (
            max_retries if max_retries is not None else int(os.environ.get("LLM_MAX_RETRIES", "3"))
        )
        self.temperature_supported = True
        self.reasoning_effort_supported = bool(self.reasoning_effort)
        # Only parameters the provider *refused* land here. `..._supported`
        # cannot answer this on its own: `reasoning_effort_supported` is False
        # when the parameter was never configured, and reporting that as a
        # dropped parameter would describe a run as incomparable when nothing
        # was dropped at all.
        self.dropped_parameters: list[str] = []
        # True until a provider refuses the `tools` parameter itself. Recorded
        # rather than worked around: an agent whose tools were dropped would
        # answer from the model's own memory, which is exactly the fabricated
        # number this project forbids, and it would look like a normal answer.
        self.tools_supported = True
        self.retries_used = 0
        self.call_log: list[tuple[float, str]] = []
        self.prompt_tokens = 0
        self.completion_tokens = 0

    def _optional_params(self) -> dict[str, object]:
        params: dict[str, object] = {}
        if self.temperature_supported:
            params["temperature"] = self.temperature
        if self.reasoning_effort_supported:
            params["reasoning_effort"] = self.reasoning_effort
        return params

    def _record_usage(self, response: object) -> None:
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
        self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)

    def _sleep(self, seconds: float) -> None:
        """Separate method so tests can wait for nothing."""
        time.sleep(seconds)

    def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> AssistantTurn:
        import litellm

        litellm.suppress_debug_info = True

        attempts_left = self.max_retries
        backoff = 1.0
        while True:
            started = time.perf_counter()
            try:
                response = litellm.completion(
                    model=self.model,
                    messages=messages,
                    tools=tools,
                    timeout=self.timeout_s,
                    **self._optional_params(),
                )
            except Exception as exc:
                self.call_log.append((time.perf_counter() - started, type(exc).__name__))
                rejected = next(
                    (
                        name
                        for name in ("temperature", "reasoning_effort")
                        if is_unsupported(exc, name) and getattr(self, f"{name}_supported")
                    ),
                    None,
                )
                if rejected is not None:
                    setattr(self, f"{rejected}_supported", False)
                    self.dropped_parameters.append(rejected)
                    continue
                if is_unsupported(exc, "tools") and self.tools_supported:
                    # Deliberately fatal. Retrying without tools would produce
                    # an answer with no tool output behind it; the caller has
                    # to pick a model that supports function calling.
                    self.tools_supported = False
                    msg = (
                        f"model {self.model!r} does not support tool calling, and answering "
                        f"without tools would mean inventing the numbers: {exc}"
                    )
                    raise ToolCallingUnsupported(msg) from exc
                if is_daily_quota(exc):
                    raise QuotaExhausted(str(exc)) from exc
                if attempts_left > 0 and is_transient(exc):
                    attempts_left -= 1
                    self.retries_used += 1
                    self._sleep(backoff)
                    backoff *= 2
                    continue
                raise
            self.call_log.append((time.perf_counter() - started, "ok"))
            self._record_usage(response)
            return self._to_turn(response)

    def _to_turn(self, response: Any) -> AssistantTurn:
        message = response.choices[0].message
        calls: list[ToolCall] = []
        for index, raw_call in enumerate(getattr(message, "tool_calls", None) or []):
            raw_arguments = raw_call.function.arguments or ""
            arguments, parse_error = _parse_arguments(raw_arguments)
            calls.append(
                ToolCall(
                    # Some providers omit the id; the transcript needs one to
                    # pair the result with the request, so one is synthesised.
                    id=getattr(raw_call, "id", None) or f"call_{index}",
                    name=raw_call.function.name,
                    arguments=arguments,
                    raw_arguments=raw_arguments,
                    parse_error=parse_error,
                )
            )
        raw_message = (
            message.model_dump() if hasattr(message, "model_dump") else {"role": "assistant"}
        )
        return AssistantTurn(
            content=message.content or "",
            tool_calls=tuple(calls),
            raw_message=raw_message,
        )
