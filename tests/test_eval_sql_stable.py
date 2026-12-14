"""The stable-set gate, and the three ways it could lie.

The gate's whole justification is resolution: it must fail on the regression
day 20's threshold let through, and pass a healthy run that landed anywhere in
the measured 78.6-92.9% range. Both halves are asserted here against
synthesised suites; the live two-armed measurement is in
`reports/eval_sql_stable_gate.md`.
"""

from __future__ import annotations

import datetime as dt

import pytest

from football_ai.evals.sql import stable
from football_ai.evals.sql.goldset import GATE_QUESTION_IDS
from football_ai.evals.sql.runner import QuestionResult, SuiteResult

CATEGORY_OF = {qid: qid.rsplit("-", 1)[0] for qid in GATE_QUESTION_IDS}


def _result(qid: str, correct: bool | None) -> QuestionResult:
    return QuestionResult(
        id=qid,
        category=CATEGORY_OF.get(qid, "totals"),
        question="soru",
        model="stub/stub-model",
        generated_sql="select 1 limit 1",
        executes=correct is not None,
        correct=correct,
        required_columns=True,
        no_forbidden=True,
        infra_error=correct is None,
        reference_failed=False,
        repairs_used=0,
        structure_differs=False,
        reason="" if correct else "expected 8, got 0",
        seconds=1.0,
    )


def _suite(verdicts: dict[str, bool | None]) -> SuiteResult:
    return SuiteResult(
        model="stub/stub-model",
        started_at=dt.datetime(2026, 12, 14, tzinfo=dt.UTC),
        results=tuple(_result(qid, correct) for qid, correct in verdicts.items()),
        temperature_supported=True,
        reasoning_effort_supported=True,
        retries_used=0,
        seconds=1.0,
    )


@pytest.fixture
def stable_set() -> stable.StableSet:
    return stable.load()


def _healthy(stable_set: stable.StableSet, **overrides: bool | None) -> SuiteResult:
    """A run shaped like the three measured healthy ones."""
    verdicts: dict[str, bool | None] = {qid: True for qid in stable_set.stable}
    verdicts.update({qid: False for qid in stable_set.volatile})
    verdicts.update({qid: False for qid in stable_set.failing})
    verdicts.update({qid: None for qid in stable_set.unscored})
    verdicts.update(overrides)
    return _suite(verdicts)


class TestShippedFile:
    def test_the_file_classifies_every_gate_question_exactly_once(
        self, stable_set: stable.StableSet
    ) -> None:
        assert sorted(stable_set.classified) == sorted(GATE_QUESTION_IDS)

    def test_the_question_the_broken_prompt_broke_is_gated(
        self, stable_set: stable.StableSet
    ) -> None:
        """Day 20's negative test failed `percentiles-01` with the silent empty
        result D-023 predicted. If it were not in the stable set, this gate
        would be no sharper than the threshold it was built to replace."""
        assert "percentiles-01" in stable_set.stable

    def test_the_always_failing_question_is_not_gated(self, stable_set: stable.StableSet) -> None:
        """Gating a question that never passes makes CI permanently red, and
        deleting it from the suite would hide a real defect."""
        assert "transfers-02" in stable_set.failing
        assert "transfers-02" not in stable_set.stable

    def test_an_unscored_question_can_never_be_stable(self, stable_set: stable.StableSet) -> None:
        assert set(stable_set.unscored).isdisjoint(stable_set.stable)


class TestParsing:
    def test_an_empty_stable_set_is_refused(self) -> None:
        with pytest.raises(stable.StableSetError):
            stable.parse({"runs": 3, "stable": []})

    def test_a_single_run_cannot_define_stability(self) -> None:
        """One run cannot tell a stable question from a lucky one - the
        finding this whole file records."""
        with pytest.raises(stable.StableSetError):
            stable.parse({"runs": 1, "stable": ["totals-01"]})

    def test_a_question_in_two_classes_is_refused(self) -> None:
        with pytest.raises(stable.StableSetError):
            stable.parse(
                {"runs": 3, "stable": ["totals-01"], "volatile": ["totals-01"]},
            )


class TestGate:
    def test_a_healthy_run_passes_even_at_the_worst_measured_accuracy(
        self, stable_set: stable.StableSet
    ) -> None:
        """78.6% was a real healthy run. The gate has to let it through, or it
        trades day 20's false green for a false red on every third PR."""
        verdict = stable.check(_healthy(stable_set), stable_set)
        assert verdict.passed
        assert len(verdict.held) == len(stable_set.stable)

    def test_the_broken_prompt_regression_fails_the_gate(
        self, stable_set: stable.StableSet
    ) -> None:
        suite = _healthy(stable_set, **{"percentiles-01": False})
        verdict = stable.check(suite, stable_set)
        assert not verdict.passed
        assert [result.id for result in verdict.regressed] == ["percentiles-01"]

    def test_an_unscored_stable_question_is_not_a_pass(self, stable_set: stable.StableSet) -> None:
        suite = _healthy(stable_set, **{"totals-01": None})
        verdict = stable.check(suite, stable_set)
        assert not verdict.passed
        assert verdict.unscored == ("totals-01",)
        assert not verdict.regressed

    def test_a_narrowed_suite_reports_missing_rather_than_passing(
        self, stable_set: stable.StableSet
    ) -> None:
        suite = _suite({"totals-01": True})
        verdict = stable.check(suite, stable_set)
        assert not verdict.passed
        assert len(verdict.missing) == len(stable_set.stable) - 1
        assert stable.applies_to(suite, stable_set) is False

    def test_the_description_names_the_regression_and_its_denominator(
        self, stable_set: stable.StableSet
    ) -> None:
        suite = _healthy(stable_set, **{"percentiles-01": False})
        lines = stable.describe(stable.check(suite, stable_set), stable_set)
        assert f"/{len(stable_set.stable)}" in lines[0]
        assert any("percentiles-01" in line and "GERİLEME" in line for line in lines)

    def test_metrics_carry_held_and_total_together(self, stable_set: stable.StableSet) -> None:
        metrics = stable.summarise(stable.check(_healthy(stable_set), stable_set), stable_set)
        assert metrics["stable_held"] == metrics["stable_total"]
        assert metrics["stable_regressed"] == 0.0
