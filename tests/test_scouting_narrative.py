"""Day 14: the prose layer, driven by a scripted client.

No network and no key. What is being tested is the contract around the model,
not the model: the payload it is allowed to see, the keys it is allowed to
return, the one repair attempt, and that a narrative always arrives audited.
"""

from __future__ import annotations

import json

import pytest

# Same evidence builder as the schema tests. pytest puts `tests/` on sys.path
# (there is no package `__init__`), so one report fixture serves both files
# rather than two drifting copies.
from test_scouting_report import report

from football_ai.scouting import narrative as narrative_module
from football_ai.scouting.narrative import (
    NarrativeUnavailable,
    evidence_payload,
    write_narrative,
)

GOOD = {
    "summary": "Yüksek hacimli bir forvet.",
    "role": "Ceza sahası içinde bitirici.",
    "strengths": ["npxG üretimi liginin üst diliminde."],
    "weaknesses": ["Pas hacmi düşük."],
    "sample_comment": "Örneklem tam sezona yakın.",
}


class ScriptedClient:
    """Answers from a list, so a repair attempt is observable."""

    model = "scripted/model"

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]]) -> str:
        self.calls.append([dict(message) for message in messages])
        return self.answers.pop(0)


def test_evidence_payload_hides_what_the_model_must_not_restate() -> None:
    payload = evidence_payload(report())
    assert payload["player"] == "Test Oyuncu"
    assert payload["categories"][0]["metrics"][0]["percentile"] == 87.5
    # Definitions, formulas and limitations are rendered verbatim elsewhere;
    # handing them over invites a paraphrase of a fixed text.
    assert "limitations" not in payload
    assert "definition" not in payload["categories"][0]["metrics"][0]
    assert "formula" not in payload["categories"][0]["metrics"][0]


def test_only_degraded_coverage_checks_are_sent() -> None:
    assert evidence_payload(report())["degraded_data_checks"] == []


def test_a_clean_narrative_is_attached_and_audited() -> None:
    client = ScriptedClient(json.dumps(GOOD, ensure_ascii=False))
    narrated = write_narrative(report(), client=client)
    assert narrated.narrative is not None
    assert narrated.narrative.summary == GOOD["summary"]
    assert narrated.narrative.model == "scripted/model"
    assert narrated.narrative_unsupported_numbers == []
    assert len(client.calls) == 1


def test_a_fenced_code_block_is_accepted() -> None:
    client = ScriptedClient(f"```json\n{json.dumps(GOOD, ensure_ascii=False)}\n```")
    assert write_narrative(report(), client=client).narrative is not None


def test_extra_keys_are_dropped_rather_than_stored() -> None:
    payload = {**GOOD, "npxg_per90": 0.42, "model": "claimed/model"}
    narrated = write_narrative(report(), client=ScriptedClient(json.dumps(payload)))
    assert narrated.narrative is not None
    assert not hasattr(narrated.narrative, "npxg_per90")
    # The model name is recorded by this process, not claimed by the answer.
    assert narrated.narrative.model == "scripted/model"


def test_a_number_the_evidence_does_not_support_survives_into_the_audit() -> None:
    payload = {**GOOD, "summary": "Sezonda 14 gol attı."}
    narrated = write_narrative(report(), client=ScriptedClient(json.dumps(payload)))
    assert narrated.narrative_unsupported_numbers == ["14"]


def test_invalid_json_gets_exactly_one_repair_attempt() -> None:
    client = ScriptedClient("not json at all", json.dumps(GOOD, ensure_ascii=False))
    narrated = write_narrative(report(), client=client)
    assert narrated.narrative is not None
    assert len(client.calls) == 2
    assert "Answer again" in client.calls[1][-1]["content"]


def test_a_second_failure_is_reported_not_retried() -> None:
    client = ScriptedClient("nope", "still nope")
    with pytest.raises(NarrativeUnavailable):
        write_narrative(report(), client=client)
    assert len(client.calls) == 2


def test_a_missing_required_field_is_a_schema_failure() -> None:
    bad = json.dumps({"summary": "x", "role": "y"})  # no strengths
    with pytest.raises(NarrativeUnavailable, match="did not match the schema"):
        write_narrative(report(), client=ScriptedClient(bad, bad))


def test_a_json_array_is_refused() -> None:
    with pytest.raises(NarrativeUnavailable, match="must be a JSON object"):
        write_narrative(report(), client=ScriptedClient("[1, 2]", "[1, 2]"))


def test_the_prompt_forbids_inventing_numbers_and_pins_the_language() -> None:
    # Asserted because both lines are load-bearing: the schema cannot stop a
    # number being typed into a sentence, and the report is read in Turkish
    # while the metric keys are English.
    assert "may not write a number that is not in it" in narrative_module.SYSTEM_PROMPT
    assert "Write in Turkish" in narrative_module.SYSTEM_PROMPT
    assert "percentile of 100 is always the best" in narrative_module.SYSTEM_PROMPT
