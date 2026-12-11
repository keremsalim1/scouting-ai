"""MLflow logging for an xG model run.

`import mlflow` is inside the function, the same posture as the three eval
tracking modules: CI has no mlflow (it is a dev dependency), and importing this
module at collection time would make the whole package unimportable there.

`TRACKING_URI` comes from `football_ai.mlflow_store`, not from
`evals/rag/tracking.py` where it used to live. `ml/` is production code and
`evals/` measures production code; importing it the other way would make the
eval package a runtime dependency of model training.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from football_ai.mlflow_store import TRACKING_URI

if TYPE_CHECKING:  # pragma: no cover - typing only
    from football_ai.ml.xg.report import XgModelRun

EXPERIMENT = "xg-model"


def params_for(run: XgModelRun) -> dict[str, Any]:
    """Everything that can move a number in this run."""
    params: dict[str, Any] = {
        "population": run.exclusions.kept,
        "grid_size": len(run.grid),
        "n_scored": run.comparable.n_scored,
        "n_dropped_null_xg": run.comparable.n_dropped_null_xg,
        "write_status": run.write.status,
        "model_version": run.write.model_version,
    }
    params.update({f"split_{name}": size for name, size in run.split_sizes.items()})
    params.update({f"lgbm_{key}": value for key, value in run.determinism_params.items()})
    return params


def metrics_for(run: XgModelRun) -> dict[str, float]:
    """One triple per model, so a regression is visible per model and not pooled."""
    out: dict[str, float] = {"duration_seconds": run.duration_seconds}
    for score in run.scores:
        out[f"{score.name}_log_loss"] = score.log_loss
        out[f"{score.name}_brier"] = score.brier
        out[f"{score.name}_ece"] = score.ece
        out[f"{score.name}_ece_low"] = score.ece_ci.low
        out[f"{score.name}_ece_high"] = score.ece_ci.high
        out[f"{score.name}_bins_effective"] = float(score.calibration.n_bins_effective)
    return out


def log_run(run: XgModelRun, *, run_name: str = "train-xg") -> str | None:
    """Log one run; return the MLflow run id, or None if mlflow is absent."""
    try:
        import mlflow
    except ImportError:  # pragma: no cover - mlflow is a dev dependency
        return None
    if mlflow is None:
        return None

    mlflow.set_tracking_uri(TRACKING_URI)
    mlflow.set_experiment(EXPERIMENT)
    with mlflow.start_run(run_name=run_name) as active:
        mlflow.log_params(params_for(run))
        mlflow.log_metrics(metrics_for(run))
        return active.info.run_id
