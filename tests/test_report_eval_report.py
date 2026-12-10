"""Day 17: the three rates, their denominators, and what the gate does.

The case that gets the most attention here is the unmeasured one.
Faithfulness needs a provider, so a run without one has to report the
criterion as open - not as passed, which would make a free run look like a
full acceptance run, and not as failed, which would make every commit red for
a criterion nobody tried to measure.
"""

from __future__ import annotations

from test_scouting_report import report

from football_ai.evals.reports.goldset import GoldSet, Subject, Thresholds
from football_ai.evals.reports.judge import JudgedClaim, JudgeVerdict, NarrativeScore
from football_ai.evals.reports.mandatory import Check
from football_ai.evals.reports.report import Rate, gate, resources, scores, to_markdown
from football_ai.evals.reports.runner import SubjectResult, SuiteResult
from football_ai.evals.reports.verify import Cell, ReportVerification


def subject(index: int = 0) -> Subject:
    return Subject(
        id=f"cell-{index}",
        player_id=index,
        comp="eng",
        position_group="FW",
        qualified=True,
        rule="cell_mean_minutes",
    )


def verification(correct: int, wrong: int = 0, unverified: int = 0) -> ReportVerification:
    result = ReportVerification(subject_id="s", player_id=1)
    for index in range(correct):
        result.cells.append(Cell(name=f"ok{index}", reported=1, expected=1, ok=True))
    for index in range(wrong):
        result.cells.append(Cell(name=f"bad{index}", reported=1, expected=2, ok=False))
    for index in range(unverified):
        result.cells.append(
            Cell(name=f"skip{index}", reported=1, expected=None, ok=True, verified=False, note="n")
        )
    return result


def narrative_score(supported: int, unsupported: int = 0, **overrides: object) -> NarrativeScore:
    claims = [JudgedClaim(claim="s", verdict="supported") for _ in range(supported)]
    claims += [JudgedClaim(claim="u", verdict="unsupported") for _ in range(unsupported)]
    return NarrativeScore(
        subject_id="s",
        verdict=JudgeVerdict(claims=claims, **overrides),  # type: ignore[arg-type]
        unsupported_numbers=[],
    )


def suite(*results: SubjectResult, **overrides: object) -> SuiteResult:
    base: dict[str, object] = {
        "model": "scripted/model",
        "season": "2526",
        "thresholds_numeric": 0.98,
        "thresholds_mandatory": 1.0,
        "thresholds_faithfulness": 0.85,
        "total_subjects": len(results),
    }
    built = SuiteResult(**{**base, **overrides})  # type: ignore[arg-type]
    built.results = list(results)
    return built


def result(
    *,
    correct: int = 10,
    wrong: int = 0,
    unverified: int = 0,
    checks: list[Check] | None = None,
    score: NarrativeScore | None = None,
    index: int = 0,
) -> SubjectResult:
    return SubjectResult(
        subject=subject(index),
        report=report(),
        verification=verification(correct, wrong, unverified),
        checks=checks if checks is not None else [Check(name="attribution", ok=True)],
        elapsed_s=1.0,
        narrative_score=score,
    )


# --------------------------------------------------------------------------
# Denominators
# --------------------------------------------------------------------------


def test_a_rate_refuses_to_be_quoted_without_its_denominator() -> None:
    assert "7/10" in str(Rate(7, 10))
    assert "ölçülmedi" in str(Rate(0, 0))
    assert Rate(0, 0).value is None


def test_numeric_accuracy_counts_cells_and_mandatory_counts_reports() -> None:
    measured = scores(suite(result(correct=98, wrong=2), result(correct=100)))
    assert measured.numeric.total == 200
    assert measured.numeric.hits == 198
    assert measured.mandatory.total == 2


def test_unverified_cells_leave_the_denominator() -> None:
    measured = scores(suite(result(correct=10, unverified=5)))
    assert measured.numeric.total == 10
    assert measured.unverified_cells == 5


def test_faithfulness_counts_claims_not_reports() -> None:
    measured = scores(
        suite(
            result(score=narrative_score(9, 1), index=0),
            result(score=narrative_score(10), index=1),
        )
    )
    assert measured.faithfulness.total == 20
    assert measured.faithfulness.hits == 19


# --------------------------------------------------------------------------
# The gate
# --------------------------------------------------------------------------


def test_everything_green_passes() -> None:
    passed, reasons = gate(suite(result(correct=100, score=narrative_score(10))))
    assert passed
    assert reasons == []


def test_numeric_accuracy_below_threshold_fails() -> None:
    passed, reasons = gate(suite(result(correct=90, wrong=10, score=narrative_score(10))))
    assert not passed
    assert any("sayısal doğruluk" in reason for reason in reasons)


def test_one_missing_mandatory_field_fails_the_whole_criterion() -> None:
    passed, reasons = gate(
        suite(
            result(
                correct=100,
                checks=[Check(name="attribution", ok=False, detail="no credit")],
                score=narrative_score(10),
            )
        )
    )
    assert not passed
    assert any("zorunlu alanlar" in reason for reason in reasons)


def test_an_unmeasured_faithfulness_is_reported_open_not_passed() -> None:
    passed, reasons = gate(suite(result(correct=100)))
    assert passed is True
    assert any("faithfulness ölçülmedi" in reason for reason in reasons)


def test_faithfulness_below_threshold_fails() -> None:
    passed, reasons = gate(suite(result(correct=100, score=narrative_score(8, 2))))
    assert not passed
    assert any("faithfulness" in reason and "<" in reason for reason in reasons)


def test_a_partial_run_says_so() -> None:
    built = suite(result(correct=100, score=narrative_score(10)), total_subjects=20)
    _, reasons = gate(built)
    assert any("özne işlendi" in reason for reason in reasons)


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------


def gold() -> GoldSet:
    return GoldSet(
        season="2526",
        subjects=(subject(),),
        thresholds=Thresholds(numeric_accuracy=0.98, mandatory_fields=1.0, faithfulness=0.85),
    )


def test_the_markdown_prints_every_criterion_with_its_denominator() -> None:
    built = suite(result(correct=100, score=narrative_score(9, 1)))
    text = to_markdown(built, gold())
    assert "Sayısal doğruluk" in text
    assert "100/100" in text
    assert "9/10" in text
    assert "Yasak iddialar" in text


def test_a_prohibited_claim_is_quoted_not_counted() -> None:
    built = suite(
        result(
            correct=10,
            score=narrative_score(5, prohibited_claims=["Satılmalı."]),
        )
    )
    text = to_markdown(built, gold())
    assert "Satılmalı." in text


def test_wrong_cells_are_listed_with_both_values() -> None:
    built = suite(result(correct=9, wrong=1))
    text = to_markdown(built, gold())
    assert "`bad0`" in text


def test_cost_is_none_without_a_model_call() -> None:
    built = suite(result(correct=10), model=None)
    assert resources(built).cost is None
    assert "model çağrısı yok" in to_markdown(built, gold())
