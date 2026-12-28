"""The graph: three nodes, one loop, a hard budget.

    START -> plan --(asked for tools, budget left)--> act --+
               |                                            |
               |                                   (back to plan, up to max_steps)
               |
               +--(wrote prose)-----------------------------> END
             plan --(asked for tools, budget spent)--------> halt -> END

`plan` is the only node that talks to the model. `act` is the only node that
touches the database. Keeping them apart is what makes the loop testable
without a provider: a scripted client drives every branch, including the step
limit, at zero cost - and it is also the boundary day 21 will trace, because
"which tool, how long, how often" is a property of `act` alone.

The budget is counted in tool *rounds*, decided by the router before `act`
runs. Counting individual calls instead would let a model that asks for four
tools in one turn spend four times the budget of one that asks for one, and
asking for a profile and a similarity list together is not worse behaviour
than asking for the profile twice.

The step limit is a halt: no retry, no forced closing answer. See prompt.py -
an answer written by a model that is still looping has no tool result behind
it, which is the one thing the system prompt's first paragraph forbids.
"""

from __future__ import annotations

import json
import time
from typing import Any

from langgraph.graph import END, START, StateGraph

from football_ai.agents import tools as tool_layer
from football_ai.agents.config import AgentConfig
from football_ai.agents.config import load as load_agent_config
from football_ai.agents.llm import (
    AssistantTurn,
    LiteLLMToolClient,
    ToolCall,
    ToolCallingClient,
    ToolCallingUnsupported,
)
from football_ai.agents.prompt import initial_messages
from football_ai.agents.state import AgentRun, AgentState, ToolCallRecord
from football_ai.agents.tools import ToolContext, ToolError
from football_ai.sql_agent.generate import QuotaExhausted

# Prefix of AgentRun.error when no reply arrived, so the day 16 benchmark can
# tell a lost connection from an agent that failed.
MODEL_CALL_FAILED = "the model call failed"
_NO_CONTENT = "the provider returned neither usable content nor a tool call"


def _assistant_message(turn: AssistantTurn) -> dict[str, Any]:
    """The assistant turn, in the shape the provider expects it back.

    The provider's own message is replayed when it gave one: a tool result has
    to be paired with the exact call id that requested it, and rebuilding that
    by hand is how a transcript gets rejected mid-run. Trimmed to the three
    keys every dialect accepts - reasoning traces and usage blocks are not
    part of a transcript, and a null `content` is rejected by some providers
    while being required by others.
    """
    if turn.raw_message:
        keep = {"role", "content", "tool_calls"}
        message = {key: value for key, value in turn.raw_message.items() if key in keep}
        message.setdefault("role", "assistant")
        if message.get("content") is None:
            message["content"] = ""
        if not message.get("tool_calls"):
            message.pop("tool_calls", None)
        return message
    return {"role": "assistant", "content": turn.content}


def _tool_message(call: ToolCall, content: str) -> dict[str, Any]:
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": content,
    }


def build_graph(
    *,
    ctx: ToolContext,
    client: ToolCallingClient,
    config: AgentConfig | None = None,
) -> Any:
    """Compile the loop. `ctx` and `client` are closed over, not in the state.

    Neither is serialisable, and putting a live psycopg connection into a
    LangGraph channel would block checkpointing for a reason that has nothing
    to do with the agent.
    """
    cfg = config or ctx.config or load_agent_config()
    schemas = tool_layer.tool_schemas()

    def plan(state: AgentState) -> dict[str, Any]:
        try:
            turn = client.complete(list(state["messages"]), schemas)
        except (QuotaExhausted, ToolCallingUnsupported):
            # Raised, not recorded: the whole run is over, and turning either
            # into a result would let a benchmark log N identical failures
            # instead of stopping (day 6). Both also have an owner - the
            # quota resets on its own, the model name has to be changed.
            raise
        except Exception as exc:
            return {
                "status": "failed",
                "error": f"{MODEL_CALL_FAILED}: {type(exc).__name__}: {exc}",
                "pending": [],
            }

        if turn.wants_tools:
            return {
                "messages": [_assistant_message(turn)],
                "pending": list(turn.tool_calls),
            }
        if not turn.content.strip():
            return {"status": "failed", "error": _NO_CONTENT, "pending": []}
        return {
            "messages": [_assistant_message(turn)],
            "status": "answered",
            "answer": turn.content,
            "pending": [],
        }

    def act(state: AgentState) -> dict[str, Any]:
        """Run the requested tools and write their results into the transcript."""
        pending: list[ToolCall] = list(state.get("pending", []))
        requested = pending[: cfg.max_calls_per_step]
        dropped = len(pending) - len(requested)
        step = state.get("steps", 0) + 1

        messages: list[dict[str, Any]] = []
        records: list[ToolCallRecord] = []

        for call in requested:
            started = time.perf_counter()
            if call.parse_error is not None:
                content = f"ERROR: {call.parse_error}. Raw arguments: {call.raw_arguments}"
                ok, result_text, error = False, None, call.parse_error
            else:
                try:
                    result = tool_layer.call_tool(ctx, call.name, call.arguments)
                except QuotaExhausted:
                    raise
                except ToolError as exc:
                    content = f"ERROR: {exc}"
                    ok, result_text, error = False, None, str(exc)
                except Exception as exc:
                    content = f"ERROR: {type(exc).__name__}: {exc}"
                    ok, result_text, error = False, None, f"{type(exc).__name__}: {exc}"
                else:
                    content = result
                    ok, result_text, error = True, result, None
            messages.append(_tool_message(call, content))
            records.append(
                ToolCallRecord(
                    step=step,
                    name=call.name,
                    arguments=call.arguments,
                    ok=ok,
                    result=result_text,
                    error=error,
                    elapsed_s=round(time.perf_counter() - started, 3),
                )
            )

        if dropped:
            # Told to the model rather than dropped quietly: it asked for work
            # that was not done, and without this it writes its answer as if
            # the missing results had come back empty.
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"{dropped} further tool call(s) in that turn were not run: at most "
                        f"{cfg.max_calls_per_step} run per round. Ask again if you still need them."
                    ),
                }
            )

        return {"messages": messages, "records": records, "steps": step, "pending": []}

    def halt(state: AgentState) -> dict[str, Any]:
        return {
            "status": "step_limit",
            "answer": None,
            "error": (
                f"the agent was still asking for tools after using its whole budget of "
                f"{cfg.max_steps} tool rounds; stopped with the results collected so far"
            ),
            "pending": [],
        }

    def route(state: AgentState) -> str:
        if state.get("status") == "failed" or state.get("answer") is not None:
            return END
        if not state.get("pending"):
            # No tools asked for and no answer written: nothing left to do,
            # and looping back to `plan` on an unchanged transcript would be
            # an infinite loop charged to the user.
            return END
        return "halt" if state.get("steps", 0) >= cfg.max_steps else "act"

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("halt", halt)
    graph.add_edge(START, "plan")
    graph.add_conditional_edges("plan", route, {"act": "act", "halt": "halt", END: END})
    graph.add_edge("act", "plan")
    graph.add_edge("halt", END)
    return graph.compile()


def run_agent(
    question: str,
    *,
    ctx: ToolContext,
    client: ToolCallingClient | None = None,
    config: AgentConfig | None = None,
) -> AgentRun:
    """Answer one question. Returns the answer and everything behind it."""
    if not question.strip():
        msg = "no question was given"
        raise ValueError(msg)

    cfg = config or ctx.config or load_agent_config()
    client = client or LiteLLMToolClient()
    compiled = build_graph(ctx=ctx, client=client, config=cfg)

    # The client's token counters are cumulative over its lifetime, and a
    # suite deliberately shares one client so retries and dropped parameters
    # add up to the suite's real behaviour. So this run's own usage is a
    # **delta**, not the counter. Reading the counter made every run report
    # the running total: day 16 summed 30 of them into 2.4 M prompt tokens
    # while the last task's counter read 154 k - a triangular sum. Day 15's
    # smoke cost ($0.286) was wrong the same way.
    tokens_before = (
        getattr(client, "prompt_tokens", 0),
        getattr(client, "completion_tokens", 0),
    )

    started = time.perf_counter()
    # Bounds the graph itself, independently of the tool budget: plan and act
    # alternate, so max_steps rounds take 2 * max_steps node visits, plus
    # plan's closing turn and halt. A graph that outran its own limit would
    # raise where the loop is supposed to halt cleanly.
    final = compiled.invoke(
        {"question": question, "messages": initial_messages(question), "steps": 0, "pending": []},
        {"recursion_limit": 2 * cfg.max_steps + 4},
    )
    elapsed = time.perf_counter() - started

    status = final.get("status", "failed")
    answer = final.get("answer")
    error = final.get("error")
    if status == "answered" and not answer:
        status, answer = "failed", None
    if status == "failed" and error is None:
        error = _NO_CONTENT

    return AgentRun(
        question=question,
        status=status,
        answer=answer,
        error=error,
        tool_calls=list(final.get("records", [])),
        steps_used=final.get("steps", 0),
        max_steps=cfg.max_steps,
        model=getattr(client, "model", "unknown"),
        elapsed_s=round(elapsed, 3),
        prompt_tokens=getattr(client, "prompt_tokens", 0) - tokens_before[0],
        completion_tokens=getattr(client, "completion_tokens", 0) - tokens_before[1],
        dropped_parameters=list(getattr(client, "dropped_parameters", [])),
    )


def trace_lines(run: AgentRun) -> list[str]:
    """One line per tool call, for the CLI and the smoke report."""
    lines = []
    for record in run.tool_calls:
        args = json.dumps(record.arguments, ensure_ascii=False)
        mark = "ok" if record.ok else "ERROR"
        detail = "" if record.ok else f" - {record.error}"
        lines.append(
            f"  step {record.step}: {record.name}({args}) -> {mark} "
            f"in {record.elapsed_s:.2f}s{detail}"
        )
    return lines
