"""Day 17: the judge's parsing and arithmetic, with a scripted model.

What is testable without a provider is everything except the judgement
itself: the claim list turns into a rate, a verdict with no claims is refused
rather than read as perfection, volunteered keys are dropped, and a malformed
answer gets exactly one repair attempt. The judgement was measured against a
deliberately poisoned narrative in the day's run (two injected claims, both
caught, one as unsupported and one as contradicted), which is a measurement
and not something a unit test can assert.
"""

from __future__ import annotations

import json

import pytest
from test_scouting_report import report

from football_ai.evals.reports.judge import (
    JudgedClaim,
    JudgeUnavailable,
    JudgeVerdict,
    judge_narrative,
    judge_payload,
    prose_of,
)
from football_ai.scouting.report import ReportNarrative, attach_narrative


class ScriptedClient:
    """Answers with whatever it was handed, in order."""

    model = "scripted/judge"

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.calls.append(list(messages))
        return self.answers.pop(0)


def narrated() -> object:
    return attach_narrative(
        report(),
        ReportNarrative(
            summary="Hücum üretiminde ligin üst dilimlerinde.",
            role="Santrfor.",
            strengths=["Şut üretimi yüksek."],
            weaknesses=["Hava topunda zayıf."],
            sample_comment="Örneklem yeterli.",
        ),
    )


def verdict_json(**overrides: object) -> str:
    payload: dict[str, object] = {
        "claims": [
            {"claim": "a", "verdict": "supported", "reason": "r"},
            {"claim": "b", "verdict": "unsupported", "reason": "r"},
        ],
        "prohibited_claims": [],
        "percentile_direction_ok": True,
        "sample_honest": True,
    }
    return json.dumps({**payload, **overrides}, ensure_ascii=False)


# --------------------------------------------------------------------------
# Rates
# --------------------------------------------------------------------------


def test_faithfulness_is_supported_over_all_claims() -> None:
    verdict = JudgeVerdict(
        claims=[
            JudgedClaim(claim="a", verdict="supported"),
            JudgedClaim(claim="b", verdict="unsupported"),
            JudgedClaim(claim="c", verdict="contradicted"),
            JudgedClaim(claim="d", verdict="supported"),
        ]
    )
    assert verdict.faithfulness == pytest.approx(0.5)
    assert len(verdict.unsupported) == 1
    assert len(verdict.contradicted) == 1


def test_no_claims_is_not_perfect_faithfulness() -> None:
    assert JudgeVerdict().faithfulness is None


# --------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------


def test_a_fenced_answer_is_accepted() -> None:
    client = ScriptedClient(f"```json\n{verdict_json()}\n```")
    score = judge_narrative(narrated(), client=client, subject_id="s")
    assert score.faithfulness == pytest.approx(0.5)
    assert score.verdict.model == "scripted/judge"


def test_an_empty_claim_list_is_refused() -> None:
    client = ScriptedClient(verdict_json(claims=[]), verdict_json(claims=[]))
    with pytest.raises(JudgeUnavailable, match="listed no claims"):
        judge_narrative(narrated(), client=client, subject_id="s")


def test_one_repair_attempt_then_the_verdict_stands() -> None:
    client = ScriptedClient("not json at all", verdict_json())
    score = judge_narrative(narrated(), client=client, subject_id="s")
    assert score.verdict.total == 2
    assert len(client.calls) == 2
    # The repair turn quotes the parse failure back, so the model is told
    # what was wrong rather than asked again blindly.
    assert "That failed" in client.calls[1][-1]["content"]


def test_a_second_failure_raises_rather_than_scoring_zero() -> None:
    client = ScriptedClient("nope", "still nope")
    with pytest.raises(JudgeUnavailable):
        judge_narrative(narrated(), client=client, subject_id="s")


def test_volunteered_keys_are_dropped() -> None:
    client = ScriptedClient(verdict_json(npxg_per90=0.42))
    score = judge_narrative(narrated(), client=client, subject_id="s")
    assert not hasattr(score.verdict, "npxg_per90")


def test_an_unknown_verdict_label_is_refused() -> None:
    bad = json.dumps({"claims": [{"claim": "a", "verdict": "probably"}]})
    client = ScriptedClient(bad, bad)
    with pytest.raises(JudgeUnavailable, match="did not match the schema"):
        judge_narrative(narrated(), client=client, subject_id="s")


def test_a_report_without_prose_is_not_judged() -> None:
    with pytest.raises(JudgeUnavailable, match="no narrative"):
        judge_narrative(report(), client=ScriptedClient(), subject_id="s")


# --------------------------------------------------------------------------
# What the judge sees
# --------------------------------------------------------------------------


def test_the_judge_sees_the_same_evidence_as_the_writer() -> None:
    payload = judge_payload(narrated())
    assert set(payload) == {"evidence", "commentary"}
    # Evidence, not the finished report: the limitations and the fixed
    # definitions are not the model's to judge.
    assert "limitations" not in payload["evidence"]
    assert "Şut üretimi yüksek." in payload["commentary"]


def test_the_prose_is_passed_in_render_order() -> None:
    text = prose_of(narrated())
    assert text.index("Hücum üretiminde") < text.index("Şut üretimi yüksek.")
    assert text.index("Şut üretimi yüksek.") < text.index("Hava topunda zayıf.")


def test_the_deterministic_number_audit_runs_beside_the_judge() -> None:
    poisoned = attach_narrative(
        report(),
        ReportNarrative(
            summary="Bu sezon 11 gol attı.",
            role="Santrfor.",
            strengths=["Bitiricilik."],
            weaknesses=["Hava topu."],
            sample_comment=None,
        ),
    )
    client = ScriptedClient(verdict_json(claims=[{"claim": "a", "verdict": "supported"}]))
    score = judge_narrative(poisoned, client=client, subject_id="s")
    # The judge called it perfect; the model-free audit disagrees in public.
    assert score.faithfulness == pytest.approx(1.0)
    assert score.unsupported_numbers == ["11"]
