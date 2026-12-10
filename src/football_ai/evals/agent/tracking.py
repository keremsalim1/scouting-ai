"""Log an agent suite to MLflow: parameters beside metrics, never without them.

Same bookkeeping argument as day 11's RAG tracking. Thirty runs into a prompt
iteration, "which prompt gave 87% tool choice" has no answer unless the
prompt's parameters were stored next to the number. What MLflow does not buy
is experiment design: a phantom measurement would be logged just as neatly as
a real one, and the gold-set validator is the part that protects against that.

`import mlflow` is inside the function. CI has no mlflow and importing this
module must not fail because of that.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from football_ai.agents.config import AgentConfig
from football_ai.evals.agent.report import resources, scores
from football_ai.evals.agent.runner import SuiteResult
from football_ai.evals.rag.tracking import TRACKING_URI

EXPERIMENT = "agent-benchmark"


def params_for(suite: SuiteResult, config: AgentConfig) -> dict[str, Any]:
    """Everything that can move a number in this run."""
    return {
        "model": suite.model,
        "tasks_total": suite.total_tasks,
        "tasks_scored": suite.attempted,
        "tasks_executed": suite.executed,
        "tasks_cached": suite.cached,
        "threshold_tool_choice": suite.thresholds_tool_choice,
        "threshold_task_success": suite.thresholds_task_success,
        **dataclasses.asdict(config),
    }


def metrics_for(suite: SuiteResult) -> dict[str, float]:
    measured = scores(suite)
    used = resources(suite)
    metrics: dict[str, float] = {
        "tool_choice": measured.tool_choice.value or 0.0,
        "task_success": measured.task_success.value or 0.0,
        "grounded": measured.grounded.value or 0.0,
        "both": measured.both.value or 0.0,
        "prompt_tokens": float(used.prompt_tokens),
        "completion_tokens": float(used.completion_tokens),
        "step_limit_hits": float(used.step_limit_hits),
    }
    for name, value in (
        ("median_s", used.median_s),
        ("p95_s", used.p95_s),
        ("max_s", used.max_s),
        ("mean_steps", used.mean_steps),
        ("cost_usd", used.cost),
    ):
        if value is not None:
            metrics[name] = float(value)
    return metrics


def log_suite(suite: SuiteResult, config: AgentConfig, *, run_name: str) -> str | None:
    """Log one suite; return the MLflow run id, or None if mlflow is absent."""
    try:
        import mlflow
    except ImportError:  # pragma: no cover - mlflow is a dev dependency
        return None

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=run_name) as run:
        mlflow.log_params(params_for(suite, config))
        mlflow.log_metrics(metrics_for(suite))
        return run.info.run_id
