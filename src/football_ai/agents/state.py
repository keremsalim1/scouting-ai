"""The graph's state and the result the caller gets back.

Two separate shapes on purpose. `AgentState` is the working memory LangGraph
threads through the nodes - it holds the raw provider transcript, which is
verbose, provider-shaped and of no interest to an HTTP client. `AgentRun` is
the answer plus its provenance, validated by Pydantic so the API, the UI and
day 16's benchmark all read the same fields.

`tool_calls` is the part that matters. The project rule is that the LLM
produces no numbers, and the only way to check that claim is to keep what
each tool actually returned next to the prose that was written from it. Day
14's report schema and day 17's numeric validator both read this list.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal, TypedDict

from pydantic import BaseModel, Field

# "answered"   - the model stopped asking for tools and wrote prose.
# "step_limit" - the tool budget ran out while it was still asking.
# "failed"     - the loop could not continue (provider error, no content).
AgentStatus = Literal["answered", "step_limit", "failed"]


class ToolCallRecord(BaseModel):
    """One tool invocation, kept whether it succeeded or not.

    A refused call is as much a part of the trace as a successful one: day
    16 separates "chose the wrong tool" from "chose the right tool and the
    data was not there", and those two have different fixes.
    """

    step: int
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    result: str | None = None
    error: str | None = None
    elapsed_s: float


class AgentRun(BaseModel):
    question: str
    status: AgentStatus
    answer: str | None
    error: str | None = None
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    steps_used: int
    max_steps: int
    model: str
    elapsed_s: float
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # Mirrors day 5's rule that a dropped parameter is recorded rather than
    # silently accepted: a run whose temperature was refused is not
    # comparable with one where it applied.
    dropped_parameters: list[str] = Field(default_factory=list)
    data_attribution: str = "openplay (Noah Bair)"
    generated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def tools_used(self) -> list[str]:
        return [record.name for record in self.tool_calls]


def _extend(left: list[Any], right: list[Any]) -> list[Any]:
    """Reducer for the accumulating channels.

    Without it LangGraph replaces the channel with whatever the node returned,
    so the second round would drop the first round's transcript - and the
    agent would re-ask for a tool it had already run.
    """
    return [*left, *right]


class AgentState(TypedDict, total=False):
    question: str
    messages: Annotated[list[dict[str, Any]], _extend]
    records: Annotated[list[ToolCallRecord], _extend]
    # The tool calls `plan` asked for and `act` has not run yet. Overwritten
    # rather than accumulated: a leftover entry would be executed a second
    # time on the next round, and a tool call is not idempotent in cost.
    pending: list[Any]
    steps: int
    status: AgentStatus
    answer: str | None
    error: str | None
