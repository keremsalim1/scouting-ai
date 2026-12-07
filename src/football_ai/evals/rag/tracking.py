"""Log a suite to MLflow: parameters beside metrics, never without them.

What this buys is the one thing hand-kept numbers lose. Day 10 recorded its
threshold measurements by hand and they scattered across three documents;
thirty runs into a sweep, "which configuration gave 0.91" has no answer.
MLflow makes a metric inseparable from the parameters that produced it.

What it does not buy, stated so nobody mistakes it: MLflow tracks experiments,
it does not design them. Day 10's phantom 0.0231 cosine gap would have been
logged just as neatly as a real number. The gold-set validator is the part
that protects the measurement; this is the part that protects the bookkeeping.

`import mlflow` is deliberately inside the function. CI has no mlflow (it is a
dev dependency and the eval never runs there), and importing this module must
not fail because of that.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from football_ai.data.db import REPO_ROOT
from football_ai.evals.rag.report import (
    cited_refusal,
    latency,
    refusal_abstentions,
    score,
    trap_rejection,
)
from football_ai.evals.rag.runner import SuiteResult

EXPERIMENT = "rag-retrieval"

# A local sqlite file, git-ignored - the same posture as raw parquet from day 1.
#
# Not `./mlruns`: MLflow 3.18 raises on the filesystem backend ("in maintenance
# mode and will not receive further updates") unless MLFLOW_ALLOW_FILE_STORE is
# set. Opting into a deprecated backend to keep a directory layout would be
# choosing the thing the library is actively moving away from; sqlite is what
# it points at, it is still a single local file, and it needs no server.
TRACKING_DB = REPO_ROOT / "mlflow.db"
TRACKING_URI = f"sqlite:///{TRACKING_DB.as_posix()}"


def params_for(suite: SuiteResult) -> dict[str, Any]:
    """Everything that can change a number in this run.

    `thresholds_enabled` is in here rather than left implicit: the two runs of
    the same mode share every other parameter, so without it the experiment
    list would show two identical configurations with different metrics.
    """
    return {
        "mode": suite.mode,
        "thresholds_enabled": suite.thresholds_enabled,
        **dataclasses.asdict(suite.config),
    }


def metrics_for(suite: SuiteResult) -> dict[str, float]:
    scores = score(suite.results)
    rejected, total = trap_rejection(suite)
    cited, refusal_total = cited_refusal(suite)
    silenced, _ = refusal_abstentions(suite)
    median, p95 = latency(suite)
    return {
        "recall_at_5": scores.recall,
        "mrr_at_5": scores.mrr,
        "context_precision_at_5": scores.context_precision,
        "trap_rejection": rejected / total if total else 0.0,
        # Logged with its denominator: the refusal suite was created on day 12
        # and an experiment list that shows only the rate would compare a
        # pre-split run (n=0) against a post-split one as if both measured it.
        "cited_refusal": cited / refusal_total if refusal_total else 0.0,
        "refusal_false_silence": silenced / refusal_total if refusal_total else 0.0,
        "latency_median_s": median,
        "latency_p95_s": p95,
        "questions": float(scores.n),
        "traps": float(total),
        "refusals": float(refusal_total),
    }


def log_suite(
    suite: SuiteResult,
    *,
    run_name: str,
    extra_params: dict[str, Any] | None = None,
) -> None:
    import mlflow

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=run_name):
        # Params first: a crash between the two calls must not leave a metric
        # stranded without the configuration that produced it.
        mlflow.log_params({**params_for(suite), **(extra_params or {})})
        mlflow.log_metrics(metrics_for(suite))
