"""Log a report-quality suite to MLflow: parameters beside metrics.

Same bookkeeping argument as days 11 and 16. The three rates here move with
the minutes threshold, the group-size floor and the narrative model, so none
of them means anything stored on its own.

`import mlflow` is inside the function: CI has no mlflow and importing this
module must not fail because of that.
"""

from __future__ import annotations

from typing import Any

from football_ai.evals.rag.tracking import TRACKING_URI
from football_ai.evals.reports.goldset import GoldSet
from football_ai.evals.reports.report import resources, scores
from football_ai.evals.reports.runner import SuiteResult
from football_ai.metrics import MetricsConfig

EXPERIMENT = "report-quality"


def params_for(suite: SuiteResult, gold: GoldSet, config: MetricsConfig) -> dict[str, Any]:
    """Everything that can move a number in this run."""
    return {
        "model": suite.model or "none",
        "season": suite.season,
        "subjects_total": suite.total_subjects,
        "subjects_scored": suite.attempted,
        "narratives_written": suite.narratives_written,
        "narratives_cached": suite.narratives_cached,
        "threshold_numeric_accuracy": gold.thresholds.numeric_accuracy,
        "threshold_mandatory_fields": gold.thresholds.mandatory_fields,
        "threshold_faithfulness": gold.thresholds.faithfulness,
        "min_minutes": config.min_minutes,
        "min_group_size": config.min_group_size,
        "percentile_method": config.percentile_method,
    }


def metrics_for(suite: SuiteResult) -> dict[str, float]:
    measured = scores(suite)
    used = resources(suite)
    values: dict[str, float] = {
        "unverified_cells": float(measured.unverified_cells),
        "prohibited_claims": float(measured.prohibited_claims),
        "direction_failures": float(measured.direction_failures),
        "narrative_errors": float(measured.narrative_errors),
        "prompt_tokens": float(used.prompt_tokens),
        "completion_tokens": float(used.completion_tokens),
    }
    for name, rate in (
        ("numeric_accuracy", measured.numeric),
        ("mandatory_fields", measured.mandatory),
        ("faithfulness", measured.faithfulness),
        ("narrative_clean_numbers", measured.narrative_numbers),
        ("sample_honesty", measured.sample_honesty),
    ):
        if rate.value is not None:
            values[name] = rate.value
            values[f"{name}_denominator"] = float(rate.total)
    for name, value in (
        ("median_s", used.median_s),
        ("p95_s", used.p95_s),
        ("max_s", used.max_s),
        ("cost_usd", used.cost),
    ):
        if value is not None:
            values[name] = float(value)
    return values


def log_suite(
    suite: SuiteResult, gold: GoldSet, config: MetricsConfig, *, run_name: str
) -> str | None:
    """Log one suite; return the MLflow run id, or None if mlflow is absent."""
    try:
        import mlflow
    except ImportError:  # pragma: no cover - mlflow is a dev dependency
        return None

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params(params_for(suite, gold, config))
        mlflow.log_metrics(metrics_for(suite))
        return run.info.run_id
