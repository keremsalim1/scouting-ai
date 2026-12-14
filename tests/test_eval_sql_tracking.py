"""Text-to-SQL runs in MLflow: ratios never logged without their denominator."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from types import SimpleNamespace

from football_ai.evals.sql.goldset import GATE_QUESTION_IDS
from football_ai.evals.sql.runner import QuestionResult, SuiteResult
from football_ai.evals.sql.tracking import log_suite, metrics_for, params_for


def _result(
    qid: str,
    category: str,
    *,
    correct: bool | None = True,
) -> QuestionResult:
    return QuestionResult(
        id=qid,
        category=category,
        question="soru",
        model="gemini/gemini-3.1-flash-lite",
        generated_sql="select 1 limit 1",
        executes=True,
        correct=correct,
        required_columns=True,
        no_forbidden=True,
        infra_error=False,
        reference_failed=False,
        repairs_used=0,
        structure_differs=False,
        reason="",
        seconds=1.0,
    )


def _suite(*results: QuestionResult, quota: bool = False) -> SuiteResult:
    return SuiteResult(
        model="gemini/gemini-3.1-flash-lite",
        started_at=datetime.now(UTC),
        results=results
        or (
            _result("totals-01", "totals"),
            _result("rates-01", "rates", correct=False),
            _result("unanswerable-01", "unanswerable", correct=None),
        ),
        temperature_supported=False,
        reasoning_effort_supported=True,
        retries_used=0,
        seconds=12.0,
        prompt_tokens=1000,
        completion_tokens=200,
        quota_exhausted=quota,
    )


class _FakeRun:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class _FakeMlflow(SimpleNamespace):
    def __init__(self, order: list[str]) -> None:
        super().__init__()
        self._order = order
        self.params: dict = {}
        self.metrics: dict = {}

    def set_tracking_uri(self, _uri):
        self._order.append("set_tracking_uri")

    def set_experiment(self, _name):
        self._order.append("set_experiment")

    def start_run(self, **_kwargs):
        self._order.append("start_run")
        return _FakeRun()

    def log_params(self, params):
        self._order.append("log_params")
        self.params.update(params)

    def log_metrics(self, metrics):
        self._order.append("log_metrics")
        self.metrics.update(metrics)


def test_params_record_the_dropped_parameter_rather_than_implying_it_applied():
    params = params_for(_suite())
    assert params["temperature_supported"] is False
    assert params["model"] == "gemini/gemini-3.1-flash-lite"
    assert params["questions"] == 3


def test_accuracy_is_logged_with_its_denominator():
    metrics = metrics_for(_suite())
    # 1 correct of 2 scored; the unanswerable question leaves the denominator.
    assert metrics["accuracy"] == 0.5
    assert metrics["scored"] == 2.0
    assert metrics["total"] == 3.0


def test_a_run_that_scored_nothing_logs_no_accuracy_rather_than_zero():
    """Day 6's rule: "no number" and "zero" are different results.

    A 0.0 in the experiment list reads as a model that got everything wrong,
    which is what a quota-exhausted run is not.
    """
    metrics = metrics_for(_suite(_result("unanswerable-01", "unanswerable", correct=None)))
    assert "accuracy" not in metrics
    assert metrics["scored"] == 0.0


def test_per_category_accuracy_is_logged_because_one_number_names_nothing():
    metrics = metrics_for(_suite())
    assert metrics["accuracy__totals"] == 1.0
    assert metrics["accuracy__rates"] == 0.0
    assert metrics["scored__unanswerable"] == 0.0


def test_log_suite_logs_params_before_metrics(monkeypatch):
    order: list[str] = []
    fake = _FakeMlflow(order)
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    log_suite(_suite(), run_name="x", extra_params={"label": "gate-variance"})
    assert order.index("log_params") < order.index("log_metrics")
    assert fake.params["label"] == "gate-variance"


def test_the_gate_subset_matches_the_makefile():
    """The third place is the test (CLAUDE.md's `metrics.yaml` rule).

    The id list exists in the Makefile (so CI's command is readable on its own)
    and in `goldset.GATE_QUESTION_IDS` (so the variance series runs exactly the
    same questions). Drift between them would make day 21's distribution
    describe a different set than the gate it is setting a threshold for.
    """
    from pathlib import Path

    from football_ai.data.db import REPO_ROOT

    lines = Path(REPO_ROOT / "Makefile").read_text(encoding="utf-8").splitlines()
    # The recipe under the target, not "any line mentioning unanswerable-01":
    # `eval-sql-batch3` also ends with that id, and matching it instead would
    # have compared the gate's tuple against a different batch.
    start = lines.index("eval-sql-fast:")
    recipe = next(raw for raw in lines[start + 1 :] if raw.startswith("\t"))
    ids = recipe.split("--only", 1)[1].split()[0]
    assert tuple(ids.split(",")) == GATE_QUESTION_IDS
