"""The prose half of a report: structured output, no numeric field.

The model is handed the finished evidence and asked for five text fields. It
cannot return a metric, a percentile or a rank, because the schema has no
slot for one - the same reasoning day 13 applied to tool arguments, moved to
the output side. What it can still do is type a number into a sentence, so
`report.unsupported_numbers` audits the prose against the evidence and the
report prints its own violations.

Why `response_format` is requested but not required: providers disagree on
whether they support JSON mode, and a rejected parameter fails the whole
call. It is dropped and the drop is recorded (day 5's rule), after which the
prompt alone has to carry the format - which is why the prompt states the
exact keys and the parser tolerates a fenced code block.

One repair attempt, not a loop. If the second answer is still not the schema,
the report is served without a narrative: the evidence half is complete on
its own, and an empty report is never the better outcome. Day 6 measured the
repair loop on text-to-SQL at 0 uses out of 40, so a second attempt here is
already generous.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

from pydantic import ValidationError

from football_ai.data.db import load_env
from football_ai.scouting.report import (
    ReportNarrative,
    ScoutingReport,
    attach_narrative,
)
from football_ai.sql_agent.generate import (
    DEFAULT_MODEL,
    QuotaExhausted,
    is_daily_quota,
    is_transient,
    is_unsupported,
)

SYSTEM_PROMPT = """\
You are a football scouting analyst. You are given one player's measured \
season data as JSON and you write the commentary section of a scouting \
report.

You do not know any football numbers yourself. Every metric, percentile, \
rank, minute and match count you might mention is in the JSON. You may not \
write a number that is not in it - not as an estimate, not rounded up to a \
"roughly", not as a count of anything you inferred. Prefer describing the \
level in words ("liginin en iyi yüzde onluk diliminde") over repeating the \
figure; the tables beside your text already carry every number.

What the JSON means:
  * A percentile of 100 is always the best in the comparison group, including \
for metrics where a lower raw value is better. Never invert it yourself.
  * `comparison_group_size` is the population a percentile was computed \
against. A percentile from a small group is weak evidence; say so.
  * `comparison_scope` of "insufficient" means no percentile could be given. \
`below_minutes_threshold` means the player did not play enough minutes to be \
ranked at all - then the raw value still stands, but it is noisy.
  * `possession_adjusted_value` exists only for defending metrics, and is the \
value a scout should read: a defender in a dominant team has fewer chances to \
defend.
  * `similarity` is similarity of playing style, never of quality.

Write in Turkish. Be specific and restrained: no transfer advice, no \
prediction of future performance, no comparison to players outside the JSON, \
no claims about age, contract, injuries, mentality or physique - none of that \
is in this data set.

Answer with a single JSON object and nothing else, with exactly these keys:
  "summary"        - 2-4 sentences: what kind of player the data shows.
  "role"           - 1-3 sentences: the role the numbers suggest on the pitch.
  "strengths"      - array of 2-4 short sentences, each tied to a metric or \
category named in the JSON. If nothing stands out, say that in one entry.
  "weaknesses"     - array of 1-4 short sentences. If the sample is too small \
to judge, say that instead of inventing a weakness.
  "sample_comment" - one sentence on how much the sample supports the above \
(minutes, matches, comparison group sizes), or null.\
"""

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")


class NarrativeUnavailable(RuntimeError):
    """The model did not produce a usable narrative. The report still renders."""


class NarrativeClient(Protocol):
    """Anything that can answer one prompt with text.

    Narrow so the tests drive it with a scripted fake: the evidence payload,
    the repair attempt and the numeric audit are all provider-independent and
    must be testable without a network call or a budget.
    """

    def complete(self, messages: list[dict[str, str]]) -> str: ...


def evidence_payload(report: ScoutingReport) -> dict[str, Any]:
    """What the model is allowed to see: the evidence, nothing else.

    Trimmed rather than dumped whole. The metric definitions and formulas are
    left out (they are rendered verbatim next to the table and the model does
    not need to restate them), and so are the limitations, which are fixed
    text the model must not paraphrase.
    """
    return {
        "player": report.player,
        "teams": report.teams,
        "competition": report.comp_name,
        "season": report.season_label,
        "position_group": report.position_group,
        "position_group_broad": report.position_group_broad,
        "minutes_played": report.minutes_played,
        "matches": report.matches,
        "min_minutes_threshold": report.min_minutes_threshold,
        "qualified_for_percentiles": report.qualified,
        "sample_warning": report.sample_warning,
        "avg_opponent_possession_pct": report.avg_opponent_possession_pct,
        "categories": [
            {
                "category": category.category,
                "label": category.label,
                "category_score_percentile": category.score,
                "metrics": [
                    {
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
            for category in report.categories
        ],
        "xg": {
            "applicable": report.xg.applicable,
            "reason": report.xg.reason,
            "metrics": [
                {
                    "label": metric.label,
                    "value": metric.value,
                    "percentile": metric.percentile,
                }
                for metric in report.xg.metrics
            ],
        },
        "similar_players": {
            "unavailable_reason": report.similarity.unavailable_reason,
            "comparison_pool_size": report.similarity.comparison_pool_size,
            "profiles": [
                {
                    "rank": profile.rank,
                    "player": profile.player,
                    "teams": profile.teams,
                    "competition": profile.comp,
                    "position_group": profile.position_group,
                    "similarity": profile.similarity,
                }
                for profile in report.similarity.profiles
            ],
        },
        "degraded_data_checks": [
            {"check": check.metric, "status": check.status, "value": check.value}
            for check in report.coverage.checks
            if check.status != "pass"
        ],
    }


def _parse(text: str) -> ReportNarrative:
    cleaned = _FENCE.sub("", text.strip())
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        msg = f"the narrative was not valid JSON: {exc}"
        raise NarrativeUnavailable(msg) from exc
    if not isinstance(payload, dict):
        msg = f"the narrative must be a JSON object, got {type(payload).__name__}"
        raise NarrativeUnavailable(msg)
    # Only the declared keys survive. A model that volunteers
    # {"npxg_per90": 0.42} must not have it stored as narrative content, and
    # Pydantic's default is to ignore extras silently rather than refuse.
    allowed = {key: payload.get(key) for key in ReportNarrative.model_fields if key != "model"}
    try:
        return ReportNarrative.model_validate(allowed)
    except ValidationError as exc:
        msg = f"the narrative did not match the schema: {exc}"
        raise NarrativeUnavailable(msg) from exc


def write_narrative(
    report: ScoutingReport,
    *,
    client: NarrativeClient | None = None,
) -> ScoutingReport:
    """Return the report with an audited narrative attached.

    Raises `NarrativeUnavailable` when no usable prose came back, so the
    caller decides whether to serve the evidence-only report (the API does)
    or to fail (the CLI does, when the narrative was explicitly asked for).
    """
    client = client or LiteLLMNarrativeClient()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": json.dumps(evidence_payload(report), ensure_ascii=False, indent=1),
        },
    ]
    try:
        narrative = _parse(client.complete(messages))
    except NarrativeUnavailable as first:
        messages.append(
            {
                "role": "user",
                "content": f"That failed: {first}. Answer again "
                "with a single JSON object using exactly the keys listed above.",
            }
        )
        narrative = _parse(client.complete(messages))

    model = getattr(client, "model", None)
    return attach_narrative(report, narrative.model_copy(update={"model": model}))


class LiteLLMNarrativeClient:
    """One completion, with day 5's failure classification reused.

    Not `agents.llm.LiteLLMToolClient`: that one declares tools and this call
    must not have any. A model that can call a tool here would be able to
    fetch a number the evidence does not contain, which is the one thing the
    schema is shaped to prevent.
    """

    def __init__(
        self,
        model: str | None = None,
        temperature: float | None = None,
        timeout_s: float | None = None,
        max_retries: int | None = None,
    ) -> None:
        load_env()
        self.model = (
            model or os.environ.get("REPORT_MODEL") or os.environ.get("LLM_MODEL", DEFAULT_MODEL)
        )
        self.temperature = (
            temperature
            if temperature is not None
            # Not 0 like text-to-SQL: there the output is a query that is
            # either right or wrong, here it is prose, and a greedy decode
            # reads like a template filled in. Still low - this is a report,
            # not an essay.
            else float(os.environ.get("REPORT_TEMPERATURE", "0.3"))
        )
        self.timeout_s = (
            timeout_s if timeout_s is not None else float(os.environ.get("REPORT_TIMEOUT_S", "90"))
        )
        self.max_retries = (
            max_retries if max_retries is not None else int(os.environ.get("LLM_MAX_RETRIES", "3"))
        )
        self.temperature_supported = True
        self.json_mode_supported = True
        self.dropped_parameters: list[str] = []
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.retries_used = 0

    def _optional_params(self) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if self.temperature_supported:
            params["temperature"] = self.temperature
        if self.json_mode_supported:
            params["response_format"] = {"type": "json_object"}
        return params

    def complete(self, messages: list[dict[str, str]]) -> str:
        import litellm

        litellm.suppress_debug_info = True
        attempts_left = self.max_retries
        backoff = 1.0
        while True:
            try:
                response = litellm.completion(
                    model=self.model,
                    messages=messages,
                    timeout=self.timeout_s,
                    **self._optional_params(),
                )
            except Exception as exc:
                for name, flag in (
                    ("temperature", "temperature_supported"),
                    ("response_format", "json_mode_supported"),
                ):
                    if is_unsupported(exc, name) and getattr(self, flag):
                        setattr(self, flag, False)
                        self.dropped_parameters.append(name)
                        break
                else:
                    if is_daily_quota(exc):
                        raise QuotaExhausted(str(exc)) from exc
                    if attempts_left > 0 and is_transient(exc):
                        attempts_left -= 1
                        self.retries_used += 1
                        import time

                        time.sleep(backoff)
                        backoff *= 2
                        continue
                    raise
                continue
            usage = getattr(response, "usage", None)
            if usage is not None:
                self.prompt_tokens += int(getattr(usage, "prompt_tokens", 0) or 0)
                self.completion_tokens += int(getattr(usage, "completion_tokens", 0) or 0)
            return response.choices[0].message.content or ""


__all__ = [
    "SYSTEM_PROMPT",
    "LiteLLMNarrativeClient",
    "NarrativeClient",
    "NarrativeUnavailable",
    "evidence_payload",
    "write_narrative",
]
