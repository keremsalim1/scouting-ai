"""MLflow logging: parameters recorded beside metrics, never without them."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from types import SimpleNamespace

from football_ai.evals.rag.goldset import GoldChunk
from football_ai.evals.rag.runner import QuestionResult, SuiteResult, TrapResult
from football_ai.evals.rag.tracking import log_suite, metrics_for, params_for
from football_ai.rag.config import load as load_config


def _suite(thresholds_enabled: bool = True) -> SuiteResult:
    return SuiteResult(
        mode="dense",
        thresholds_enabled=thresholds_enabled,
        started_at=datetime.now(UTC),
        config=load_config(),
        results=(
            QuestionResult(
                id="q1",
                category="plain",
                question="soru",
                mode="dense",
                returned=(GoldChunk("shooting", 0),),
                abstained=False,
                recall=1.0,
                mrr=1.0,
                context_precision=1.0,
                seconds=0.4,
            ),
        ),
        traps=(
            TrapResult(
                id="trap-1",
                kind="missing_data",
                question="tuzak",
                mode="dense",
                abstained=True,
                relevance_score=0.01,
                seconds=0.3,
            ),
        ),
        seconds=1.0,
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

    def set_tracking_uri(self, _uri):
        self._order.append("set_tracking_uri")

    def set_experiment(self, _name):
        self._order.append("set_experiment")

    def start_run(self, **_kwargs):
        self._order.append("start_run")
        return _FakeRun()

    def log_params(self, _params):
        self._order.append("log_params")

    def log_metrics(self, _metrics):
        self._order.append("log_metrics")


def test_params_include_every_config_field_that_can_change_a_number():
    params = params_for(_suite())
    assert {
        "mode",
        "thresholds_enabled",
        "rrf_k",
        "dense_candidates",
        "lexical_candidates",
        "rerank_candidates",
        "top_n",
        "dense_abstain_threshold",
        "rerank_abstain_threshold",
        "text_search_config",
    } <= set(params)


def test_params_record_the_threshold_setting_so_the_two_runs_never_blur():
    assert params_for(_suite(thresholds_enabled=False))["thresholds_enabled"] is False


def test_metrics_include_the_four_acceptance_numbers():
    metrics = metrics_for(_suite())
    assert {
        "recall_at_5",
        "mrr_at_5",
        "context_precision_at_5",
        "trap_rejection",
        "latency_median_s",
        "latency_p95_s",
    } <= set(metrics)


def test_log_suite_logs_params_before_metrics(monkeypatch):
    # a metric recorded without its parameters is a number nobody can
    # reproduce, so params go first: a crash mid-logging must not leave a
    # metric stranded without its configuration
    order: list[str] = []
    monkeypatch.setitem(sys.modules, "mlflow", _FakeMlflow(order))
    log_suite(_suite(), run_name="x")
    assert order.index("log_params") < order.index("log_metrics")


def test_log_suite_merges_extra_params(monkeypatch):
    captured: dict = {}
    order: list[str] = []
    fake = _FakeMlflow(order)
    fake.log_params = captured.update
    monkeypatch.setitem(sys.modules, "mlflow", fake)
    log_suite(_suite(), run_name="x", extra_params={"swept": "rrf_k"})
    assert captured["swept"] == "rrf_k"
    assert captured["mode"] == "dense"
