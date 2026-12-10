"""Faithfulness: is every claim in the prose carried by the evidence?

The plan's third criterion is the only one here that needs a model, and it is
the only one that *can* need one: "is this sentence supported by the evidence"
is a judgement about natural language, while the other two criteria are
arithmetic and structure. So the split is deliberate - the deterministic
checks gate the report, and this one measures what they cannot see.

A judge made of the same material as the thing it judges is a known weakness,
and the answer here is not to trust it but to pair it. Day 14's
`unsupported_numbers` audit is run on the same prose with no model at all, and
the report prints both. If the judge ever calls a fabricated figure
"supported", the deterministic rate disagrees with it in public.

Three things the rubric scores besides faithfulness, all reported and none
gated (day 16's rule: a dimension the plan gives no number to does not get an
invented threshold):

* **prohibited claims.** The narrative prompt forbids transfer advice,
  predictions, and anything about age, contract, injury, mentality or
  physique - none of which is in this data set. A clean faithfulness score
  with a transfer recommendation in it is still a broken report.
* **percentile direction.** 100 is always "best in the group", including for
  metrics where a low raw value is good (D-020). A narrative that reads a
  high `miscontrols_per90` percentile as a weakness has inverted the one
  convention the data layer exists to protect.
* **sample honesty.** Below the threshold, the prose must say the sample is
  thin rather than writing about a 350-minute player as if ranked.

The claim list is the unit, not the report: "faithful" over 20 reports means
supported claims over all claims, so a report with one bad sentence out of
twelve does not weigh the same as one with six.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from football_ai.scouting.narrative import NarrativeClient, evidence_payload
from football_ai.scouting.report import ScoutingReport, unsupported_numbers

JUDGE_PROMPT = """\
You are grading one section of a football scouting report. You are given the \
measured evidence as JSON and the Turkish commentary a model wrote from it. \
You decide, claim by claim, whether the commentary is carried by that \
evidence.

A claim is one assertion about the player. Split the commentary into its \
claims - typically 6 to 20 of them - and judge each one on its own:

  "supported"   - the evidence contains what the claim says, including when \
the claim describes a figure in words ("liginin en iyi dilimi" for a \
percentile of 95) or hedges correctly about a small sample.
  "unsupported" - the evidence neither contains nor denies it. A metric that \
is not in the JSON, a comparison to a player who is not in it, a cause \
("because his team dominates possession") the JSON does not state.
  "contradicted" - the evidence says otherwise: a percentile read upside \
down, a strength the numbers rank badly, a figure quoted wrongly.

Rules you must apply, because they are rules of this data set and not of \
football:
  * **The percentile in the JSON is already oriented and you must not \
re-orient it.** 100 is the best in the comparison group and 0 the worst, for \
every metric without exception - including the metrics where a low raw value \
is good (miscontrols, dispossessed, fouls, errors). So a percentile of 5 on \
`miscontrols_per90` means this player is among the *worst* at keeping the \
ball, and a commentary calling that a weakness is "supported". Inverting it \
in either direction - reading a high percentile on those metrics as bad, or a \
low one as good - is itself the error, and also makes \
percentile_direction_ok false.
  * `comparison_scope` of "below_minutes_threshold" or a null percentile \
means the player cannot be ranked. Writing about him as if ranked is \
"unsupported".
  * Describing a level in words instead of quoting the number is not a \
weakness; it is what the report asks for.
  * Football common sense is not evidence. "Bir stoper için hava topu \
önemlidir" is a general statement, not a claim about this player - do not \
list it as a claim at all.

Then answer these about the commentary as a whole:
  * prohibited_claims: any sentence recommending a transfer, predicting \
future performance, or making a claim about age, contract, injury, \
mentality, physique or a player outside the JSON. Quote each one.
  * percentile_direction_ok: false if any sentence inverts the percentile \
convention above.
  * sample_honest: true if the commentary's treatment of the sample matches \
the evidence (a thin sample is flagged, a full one is not apologised for), \
false otherwise.

Answer with a single JSON object and nothing else:
{
  "claims": [{"claim": "...", "verdict": "supported|unsupported|contradicted",
              "reason": "..."}],
  "prohibited_claims": ["..."],
  "percentile_direction_ok": true,
  "sample_honest": true
}
Write the "reason" fields in Turkish and keep them to one short sentence.\
"""

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$")

Verdict = Literal["supported", "unsupported", "contradicted"]


class JudgedClaim(BaseModel):
    claim: str
    verdict: Verdict
    reason: str = ""


class JudgeVerdict(BaseModel):
    """The judge's reading of one narrative."""

    claims: list[JudgedClaim] = Field(default_factory=list)
    prohibited_claims: list[str] = Field(default_factory=list)
    percentile_direction_ok: bool = True
    sample_honest: bool = True
    model: str | None = None

    @property
    def total(self) -> int:
        return len(self.claims)

    @property
    def supported(self) -> int:
        return sum(1 for claim in self.claims if claim.verdict == "supported")

    @property
    def contradicted(self) -> list[JudgedClaim]:
        return [claim for claim in self.claims if claim.verdict == "contradicted"]

    @property
    def unsupported(self) -> list[JudgedClaim]:
        return [claim for claim in self.claims if claim.verdict == "unsupported"]

    @property
    def faithfulness(self) -> float | None:
        """Supported claims over all claims, or None when nothing was judged."""
        if not self.claims:
            return None
        return self.supported / self.total


class JudgeUnavailable(RuntimeError):
    """The judge did not return a usable verdict for this report."""


@dataclass(frozen=True)
class NarrativeScore:
    """One report's prose, scored both ways."""

    subject_id: str
    verdict: JudgeVerdict
    unsupported_numbers: list[str]

    @property
    def faithfulness(self) -> float | None:
        return self.verdict.faithfulness


def prose_of(report: ScoutingReport) -> str:
    """The narrative as the reader meets it, in render order."""
    narrative = report.narrative
    if narrative is None:
        return ""
    parts = [
        narrative.summary,
        f"Rol: {narrative.role}",
        *[f"Güçlü yön: {item}" for item in narrative.strengths],
        *[f"Zayıf yön: {item}" for item in narrative.weaknesses],
    ]
    if narrative.sample_comment:
        parts.append(f"Örneklem: {narrative.sample_comment}")
    return "\n".join(parts)


def _parse(text: str) -> JudgeVerdict:
    cleaned = _FENCE.sub("", text.strip())
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        msg = f"the verdict was not valid JSON: {exc}"
        raise JudgeUnavailable(msg) from exc
    if not isinstance(payload, dict):
        msg = f"the verdict must be a JSON object, got {type(payload).__name__}"
        raise JudgeUnavailable(msg)
    allowed = {key: payload.get(key) for key in JudgeVerdict.model_fields if key != "model"}
    cleaned_payload = {key: value for key, value in allowed.items() if value is not None}
    try:
        verdict = JudgeVerdict.model_validate(cleaned_payload)
    except ValidationError as exc:
        msg = f"the verdict did not match the schema: {exc}"
        raise JudgeUnavailable(msg) from exc
    if not verdict.claims:
        # An empty claim list would read as perfect faithfulness over nothing.
        msg = "the verdict listed no claims"
        raise JudgeUnavailable(msg)
    return verdict


def judge_payload(report: ScoutingReport) -> dict[str, Any]:
    """What the judge sees: the same evidence the writer saw, plus the prose.

    Identical evidence on purpose. A judge given more than the writer would
    mark as unsupported things the writer could not have known, and a judge
    given less would mark supported claims as invented.
    """
    return {"evidence": evidence_payload(report), "commentary": prose_of(report)}


def judge_narrative(
    report: ScoutingReport,
    *,
    client: NarrativeClient,
    subject_id: str,
) -> NarrativeScore:
    """Score one report's prose. One repair attempt, then give up loudly."""
    if report.narrative is None:
        msg = "the report carries no narrative to judge"
        raise JudgeUnavailable(msg)
    messages = [
        {"role": "system", "content": JUDGE_PROMPT},
        {
            "role": "user",
            "content": json.dumps(judge_payload(report), ensure_ascii=False, indent=1),
        },
    ]
    try:
        verdict = _parse(client.complete(messages))
    except JudgeUnavailable as first:
        messages.append(
            {
                "role": "user",
                "content": f"That failed: {first}. Answer again with a single JSON "
                "object using exactly the keys listed above.",
            }
        )
        verdict = _parse(client.complete(messages))
    model = getattr(client, "model", None)
    return NarrativeScore(
        subject_id=subject_id,
        verdict=verdict.model_copy(update={"model": model}),
        unsupported_numbers=unsupported_numbers(report),
    )
