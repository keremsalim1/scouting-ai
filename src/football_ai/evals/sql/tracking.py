"""Log a text-to-SQL run to MLflow, like the other three suites do.

Day 21's plan line says "evals in MLflow", and this was the last suite kept
out of it - day 6 predates `mlflow_store.py`, so its numbers lived in reports
and in CLAUDE.md, which is exactly the scatter day 11 adopted MLflow to stop.
The specific thing it buys here: day 20 left an open question about the gate's
threshold ("measure the variance of a healthy prompt, then set it"), and a
variance measurement is several runs of the same configuration that have to be
comparable afterwards. Three markdown files in a scratch directory are not.

Two shapes copied deliberately from `evals/rag/tracking.py`:

* **Every ratio is logged with its denominator** (`scored`, `total`). The
  gate runs 14-15 questions and the full set runs 40; an experiment list
  showing only accuracy would compare them as if they measured the same thing,
  and at n=14 one question is 7.1 points.
* **`import mlflow` inside the function.** CI runs this suite (the gate) and
  has no mlflow - it is a dev dependency. Importing the module must not fail
  there, and `log_suite` is simply never called.

What is *not* logged: the per-question verdicts. They live in the JSON record
next to the report, which is the artefact `--merge` and `--regrade` read.
MLflow holds the comparable summary, not a second copy of the evidence.
"""

from __future__ import annotations

from typing import Any

from football_ai.evals.sql.report import by_category, cost_usd, score
from football_ai.evals.sql.runner import SuiteResult
from football_ai.mlflow_store import TRACKING_URI

EXPERIMENT = "text-to-sql"


def params_for(suite: SuiteResult) -> dict[str, Any]:
    """Everything that can move a number in this run.

    `temperature_supported` and `reasoning_effort_supported` are parameters
    rather than notes for day 5's reason: a parameter the provider refused was
    dropped, and a run where it applied is not comparable with one where it
    did not. Recording the drop is what keeps the two runs distinguishable.
    """
    return {
        "model": suite.model,
        "questions": len(suite.results),
        "temperature_supported": suite.temperature_supported,
        "reasoning_effort_supported": suite.reasoning_effort_supported,
        "quota_exhausted": suite.quota_exhausted,
        "budget_reached": suite.budget_reached,
    }


def metrics_for(suite: SuiteResult) -> dict[str, float]:
    scores = score(suite.results)
    metrics: dict[str, float] = {
        # `scored` and `total` travel with the ratio; `accuracy` is absent
        # rather than 0.0 when nothing could be scored, because a run that
        # measured nothing is not a run that scored zero (day 6).
        "scored": float(scores.scored),
        "total": float(scores.total),
        "correct": float(scores.correct),
        "executes": float(scores.executes),
        "required_columns": float(scores.required_columns),
        "no_forbidden": float(scores.no_forbidden),
        "infra_errors": float(scores.infra_errors),
        "reference_failures": float(scores.reference_failures),
        "retries_used": float(suite.retries_used),
        "seconds": float(suite.seconds),
        "prompt_tokens": float(suite.prompt_tokens),
        "completion_tokens": float(suite.completion_tokens),
    }
    if scores.accuracy is not None:
        metrics["accuracy"] = scores.accuracy
    cost = cost_usd(suite)
    if cost is not None:
        metrics["cost_usd"] = cost
    for name, category in by_category(suite).items():
        # Per category too: day 6's finding was that one overall number names
        # nothing a prompt fix can act on ("ratios 40%, totals 95%" does).
        if category.accuracy is not None:
            metrics[f"accuracy__{name}"] = category.accuracy
        metrics[f"scored__{name}"] = float(category.scored)
    return metrics


def log_suite(
    suite: SuiteResult,
    *,
    run_name: str,
    extra_params: dict[str, Any] | None = None,
    extra_metrics: dict[str, float] | None = None,
) -> None:
    import mlflow

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=run_name):
        # Params before metrics: a crash between the two must not leave a
        # metric stranded without the configuration that produced it.
        mlflow.log_params({**params_for(suite), **(extra_params or {})})
        # `extra_metrics` carries day 21's stable-set result when the gate
        # applied: held and total together, so a run where the gate did not
        # apply is absent rather than looking like a perfect score.
        mlflow.log_metrics({**metrics_for(suite), **(extra_metrics or {})})
