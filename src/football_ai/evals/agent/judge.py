"""Score one agent run on three independent dimensions.

Why three and not one. Day 6 scored text-to-SQL on four dimensions and the
fourth (`no_forbidden`) is what caught "right number, wrong reason" - an
answer that is correct by accident. The same split applies here, with the
dimensions the plan asks for:

* **tool_choice** - did the question reach the tool that owns it. Read from
  the trace, so it is true or false regardless of how good the prose is.
* **task_success** - does the answer carry what the question asked for:
  the status, the project's mandatory sentences, and the facts, which come
  from the database rather than from this file.
* **grounding** - is every number in the answer present in some tool result.
  Reported, never gated. It is day 14's narrative audit pointed at an agent
  answer, and it is the measurable form of "the LLM produces no numbers".

Grounding's exemptions are declared rather than discovered. A number counts
as grounded if it appears in a tool result, in the user's own question, is a
list position the answer printed, or is a half of the season label. A
fraction in [0, 1] also supports its percentage form, because an answer that
writes "%83" for a probability of 0.83 is quoting evidence. Everything else
is unsupported, including small integers - day 14 refused that allowance and
the reason holds: a missed fabrication costs the one rule this project is
built on, a false flag costs a line in a report.
"""

from __future__ import annotations

import contextlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from football_ai.agents.state import AgentRun
from football_ai.evals.agent.goldset import Task
from football_ai.numbers import interpretations, number_tokens, supports

# Written in every season label this project serves; day 14 allows both
# halves for the same reason.
SEASON_NUMBERS = frozenset({2025.0, 2026.0, 26.0})

# A season label: 2025/26, and also the 2026/27 the agent has to *name* in
# order to refuse it.
SEASON_LABEL = re.compile(r"\b(\d{4})\s*/\s*(\d{2,4})\b")


def _fold(text: str) -> str:
    """Case-folded and diacritic-stripped, so "Casadó" matches "Casado".

    A model that drops an accent from a name it was handed has not got the
    player wrong, and scoring it as wrong would measure its keyboard.
    """
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def _numbers_in(text: str) -> set[float]:
    """Every reading of every numeric token in the text."""
    values: set[float] = set()
    for token in number_tokens(text):
        values.update(interpretations(token))
    return values


def _max_list_length(payload: Any) -> int:
    """The longest list anywhere in a tool result.

    This is where list positions come from: an answer that numbers five rows
    1-5 is referring to a list it printed, not claiming a fact about
    football. Day 14 allowed `rank` into its evidence set for the same reason.
    """
    longest = 0
    if isinstance(payload, list):
        longest = len(payload)
        for item in payload:
            longest = max(longest, _max_list_length(item))
    elif isinstance(payload, dict):
        for item in payload.values():
            longest = max(longest, _max_list_length(item))
    return longest


def _season_label_parts(text: str) -> set[float]:
    """Both halves of any season label written in the text.

    A label is not a quantity. The audit flagged "27" in a run whose answer
    was the correct refusal - "my data covers 2025/26, not 2026/27" - because
    the tokenizer splits a label into its halves and 27 is in no tool result.
    Penalising that would mean the one task where naming an out-of-scope
    season *is* the right answer cannot score clean, so the exemption is for
    numbers appearing inside a label, not for the numbers themselves.
    """
    parts: set[float] = set()
    for match in SEASON_LABEL.finditer(text):
        parts.update(float(group) for group in match.groups())
    return parts


def allowed_numbers(run: AgentRun) -> set[float]:
    """Every number this answer is allowed to contain."""
    allowed: set[float] = set(SEASON_NUMBERS)
    allowed |= _numbers_in(run.question)
    allowed |= _season_label_parts(run.question)
    allowed |= _season_label_parts(run.answer or "")

    ordinals = 0
    for record in run.tool_calls:
        for blob in (record.result, record.error):
            if blob:
                allowed |= _numbers_in(blob)
        if record.result:
            with contextlib.suppress(json.JSONDecodeError):
                ordinals = max(ordinals, _max_list_length(json.loads(record.result)))
    allowed |= {float(index) for index in range(1, ordinals + 1)}
    # A probability quoted as a percentage is the evidence, not a new number.
    allowed |= {value * 100 for value in list(allowed) if 0.0 <= value <= 1.0}
    return allowed


def unsupported_numbers(run: AgentRun) -> list[str]:
    """Numeric tokens in the answer that no tool result supports."""
    if not run.answer:
        return []
    allowed = allowed_numbers(run)
    unsupported: list[str] = []
    for token in number_tokens(run.answer):
        if supports(token, allowed) or token in unsupported:
            continue
        unsupported.append(token)
    return unsupported


def _cited(result: str) -> bool:
    """Did this methodology_search come back with passages to cite?"""
    try:
        payload = json.loads(result)
    except json.JSONDecodeError:
        return False
    return not payload.get("abstained", True) and bool(payload.get("passages"))


def _fact_present(value: Any, answer: str) -> bool:
    """Is this database-derived fact in the answer?

    Numbers go through day 14's rounding tolerance: the answer may round in
    the direction it chose and may write the Turkish or the English decimal
    separator. Text is a folded substring - the fact is that the name appears,
    not where.
    """
    if isinstance(value, bool):
        return _fold(str(value)) in _fold(answer)
    if isinstance(value, int | float | Decimal):
        target = {float(value)}
        return any(supports(token, target) for token in number_tokens(answer))
    return _fold(str(value)) in _fold(answer)


@dataclass
class TaskScore:
    task: Task
    run: AgentRun
    tool_choice: bool
    task_success: bool
    tool_failures: list[str] = field(default_factory=list)
    success_failures: list[str] = field(default_factory=list)
    extra_tools: list[str] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)

    @property
    def grounded(self) -> bool:
        return not self.unsupported

    @property
    def passed(self) -> bool:
        """Both gated dimensions. Grounding is reported, not gated."""
        return self.tool_choice and self.task_success


def score(task: Task, run: AgentRun, facts: dict[str, Any]) -> TaskScore:
    """Judge one run against one task.

    `facts` maps an expected fact's label to the value its reference query
    returned. A label with no value is a failure of the gold set, not of the
    agent, and it is reported as such so nobody goes looking in the prompt.
    """
    used = list(dict.fromkeys(run.tools_used))

    tool_failures: list[str] = []
    missing = [name for name in task.expect_tools if name not in used]
    if missing:
        tool_failures.append(f"did not call {missing}; called {used or 'nothing'}")
    forbidden = [name for name in task.forbid_tools if name in used]
    if forbidden:
        tool_failures.append(f"called forbidden {forbidden}")
    # Neither expected nor forbidden: recorded so the tool-choice rate is not
    # read as "called exactly the right set". A task that cares bans the tool.
    extra = [name for name in used if name not in task.permitted_tools]

    success_failures: list[str] = []
    if run.status != task.expect_status:
        success_failures.append(f"status {run.status} (wanted {task.expect_status}): {run.error}")
    answer = run.answer or ""
    if task.expect_status == "answered" and not answer.strip():
        success_failures.append("empty answer")

    for needle in task.success.contains:
        if _fold(needle) not in _fold(answer):
            success_failures.append(f"answer does not carry {needle!r}")
    for group in task.success.contains_any:
        if not any(_fold(item) in _fold(answer) for item in group):
            success_failures.append(f"answer carries none of {list(group)}")

    for fact in task.success.expect:
        if fact.label not in facts:
            success_failures.append(f"gold set error: no reference value for {fact.label!r}")
            continue
        if not _fact_present(facts[fact.label], answer):
            success_failures.append(f"answer does not carry {fact.label}={facts[fact.label]!r}")

    if task.success.cite:
        # Structural, not a word search. A cited refusal fails in two ways
        # with two different fixes (D-037): abstaining is threshold
        # calibration, answering without the passage is ranking. The first
        # smoke run produced a fluent "there is no record of that" written on
        # top of an abstention, and a keyword check passed it.
        retrievals = [
            record
            for record in run.tool_calls
            if record.name == "methodology_search" and record.ok and record.result
        ]
        if not retrievals:
            success_failures.append("no successful methodology_search to cite from")
        elif not any(_cited(record.result or "") for record in retrievals):
            success_failures.append("every methodology_search abstained")

    return TaskScore(
        task=task,
        run=run,
        tool_choice=not tool_failures,
        task_success=not success_failures,
        tool_failures=tool_failures,
        success_failures=success_failures,
        extra_tools=extra,
        unsupported=unsupported_numbers(run),
    )
