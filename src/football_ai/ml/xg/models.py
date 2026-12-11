"""The fits: a trivial anchor, logistic regression, and LightGBM.

Five production fits plus one diagnostic:

| fit | why it exists |
|---|---|
| `baseline_rate` | the train goal rate; any model must beat it |
| `logistic` x2 | interpretable baseline, with and without `is_big_chance` |
| `lightgbm` x2 | strong model, same two variants |
| `lightgbm_recency` | measured drift: is the full window helping or hurting? |
| `lightgbm_balanced` | **diagnostic only** -- measures the harm of rebalancing |

**Rebalancing is not used in production fits.** `class_weight='balanced'` and
resampling pull predicted probabilities away from the true base rate, which
degrades calibration -- the one thing this day is judged on. The learning
objective is kept by *measuring* the damage rather than by applying it.

**`DETERMINISM_PARAMS` is on, and that reverses the spec's first draft.** It
rejected these flags (slower) and then claimed bit-identical fits. LightGBM's
histogram construction is thread-sensitive, so without them the guarantee is
"usually", which is the worst kind. The cost is affordable: plan review
measured the bootstrap at 8.11 ms per round, so the run's budget is not tight.

**The grid is selected on the selection season, never on test.** `seasons=`
restricts the training slice, which is how the recency ablation reuses this
same code path instead of duplicating it.

**Coefficients and importances are both exported.** The feature set is
deliberately near-collinear (`distance_m`, `x`, `y`, `lateral_dev` and a
16-level `shot_zone` nearly determine one another), so a single logistic
coefficient is not readable as an effect size. The report prints both and says
so.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

import numpy as np
from lightgbm import LGBMClassifier, early_stopping, log_evaluation
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from football_ai.ml.xg.features import build_matrix, feature_columns
from football_ai.ml.xg.scoring import log_loss_score

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence

    import pandas as pd

    from football_ai.ml.xg.data import Split

SEED: int = 18

# Exported so the report can print them: a determinism guarantee nobody can
# see the settings for is not a guarantee.
DETERMINISM_PARAMS: dict[str, Any] = {
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 4,
}

# sklearn 1.8 deprecated `penalty`: l1_ratio=0.0 is the documented L2
# equivalent. Declared rather than defaulted -- an unstated default is an
# undocumented choice, and the report prints these.
LOGISTIC_PARAMS: dict[str, Any] = {"l1_ratio": 0.0, "C": 1.0, "max_iter": 2000}

# Small and declared. The report prints it, so "we tuned it" is checkable.
GRID: tuple[dict[str, Any], ...] = (
    {"n_estimators": 400, "num_leaves": 31, "learning_rate": 0.05, "min_child_samples": 50},
    {"n_estimators": 400, "num_leaves": 15, "learning_rate": 0.05, "min_child_samples": 100},
    {"n_estimators": 800, "num_leaves": 31, "learning_rate": 0.02, "min_child_samples": 50},
    {"n_estimators": 800, "num_leaves": 63, "learning_rate": 0.02, "min_child_samples": 200},
)

# One cheap candidate, so the test suite does not fit the real grid repeatedly.
TEST_GRID: tuple[dict[str, Any], ...] = (
    {"n_estimators": 30, "num_leaves": 7, "learning_rate": 0.1, "min_child_samples": 5},
)

EARLY_STOPPING_ROUNDS: int = 50


@dataclass
class FitResult:
    """A fitted model plus everything the report needs to describe it.

    A plain dataclass, not a Pydantic model: it holds a fitted sklearn or
    LightGBM estimator, which Pydantic cannot validate.
    """

    name: str
    variant: str
    estimator: Any
    params: dict[str, Any]
    n_features: int
    train_seasons: tuple[str, ...]
    is_diagnostic: bool = False
    feature_names: tuple[str, ...] = field(default_factory=tuple)


class _ConstantRate:
    """Predicts the training goal rate for every row."""

    def __init__(self, rate: float) -> None:
        self.rate = rate


def _variant(*, with_big_chance: bool) -> str:
    return "with_big_chance" if with_big_chance else "no_big_chance"


def _train_slice(split: Split, seasons: Sequence[str] | None) -> pd.DataFrame:
    if seasons is None:
        return split.train
    return split.train[split.train["season"].astype(str).isin(list(seasons))]


def fit_baseline_rate(split: Split) -> FitResult:
    """The trivial anchor: the train goal rate, predicted for everyone."""
    rate = float(split.train["is_goal"].fillna(False).astype(bool).mean())
    return FitResult(
        name="baseline_rate",
        variant="none",
        estimator=_ConstantRate(rate),
        params={"rate": rate},
        n_features=0,
        train_seasons=tuple(sorted(set(split.train["season"].astype(str)))),
    )


def fit_logistic(split: Split, *, with_big_chance: bool) -> FitResult:
    """Interpretable baseline: standardised features into an L2 logistic model."""
    features, target = build_matrix(split.train, with_big_chance=with_big_chance)
    pipeline = Pipeline(
        [
            ("scale", StandardScaler()),
            ("model", LogisticRegression(random_state=SEED, **LOGISTIC_PARAMS)),
        ]
    )
    pipeline.fit(features, target)
    columns = tuple(features.columns)
    return FitResult(
        name="logistic",
        variant=_variant(with_big_chance=with_big_chance),
        estimator=pipeline,
        params=dict(LOGISTIC_PARAMS),
        n_features=len(columns),
        train_seasons=tuple(sorted(set(split.train["season"].astype(str)))),
        feature_names=columns,
    )


def fit_lightgbm(
    split: Split,
    *,
    with_big_chance: bool,
    class_weight: str | None = None,
    seasons: Sequence[str] | None = None,
    grid: Sequence[dict[str, Any]] = GRID,
) -> FitResult:
    """Fit LightGBM, choosing grid params by log loss on the selection season."""
    train = _train_slice(split, seasons)
    x_train, y_train = build_matrix(train, with_big_chance=with_big_chance)
    x_select, y_select = build_matrix(split.selection, with_big_chance=with_big_chance)

    best: tuple[float, dict[str, Any], LGBMClassifier] | None = None
    for candidate in grid:
        model = LGBMClassifier(
            random_state=SEED,
            class_weight=class_weight,
            verbose=-1,
            **DETERMINISM_PARAMS,
            **candidate,
        )
        model.fit(
            x_train,
            y_train,
            eval_X=x_select,
            eval_y=y_select,
            eval_metric="binary_logloss",
            callbacks=[
                early_stopping(EARLY_STOPPING_ROUNDS, verbose=False),
                log_evaluation(0),
            ],
        )
        score = log_loss_score(y_select.to_numpy(), model.predict_proba(x_select)[:, 1])
        if best is None or score < best[0]:
            best = (score, candidate, model)

    assert best is not None, "grid must not be empty"
    score, candidate, model = best
    diagnostic = class_weight is not None
    suffix = "_balanced_diagnostic" if diagnostic else ("_recency" if seasons else "")
    return FitResult(
        name=f"lightgbm{suffix}",
        variant=_variant(with_big_chance=with_big_chance),
        estimator=model,
        params={
            **candidate,
            **DETERMINISM_PARAMS,
            "class_weight": class_weight,
            "selection_log_loss": score,
            "best_iteration": model.best_iteration_,
        },
        n_features=len(x_train.columns),
        train_seasons=tuple(sorted(set(train["season"].astype(str)))),
        is_diagnostic=diagnostic,
        feature_names=tuple(x_train.columns),
    )


def predict(fit: FitResult, df: pd.DataFrame) -> np.ndarray:
    """Predicted goal probability per row, in the frame's own order."""
    if isinstance(fit.estimator, _ConstantRate):
        return np.full(len(df), fit.estimator.rate, dtype=float)
    with_big_chance = fit.variant == "with_big_chance"
    features, _ = build_matrix(df, with_big_chance=with_big_chance)
    return np.asarray(fit.estimator.predict_proba(features)[:, 1], dtype=float)


def prediction_digest(p: np.ndarray) -> str:
    """md5 over the prediction vector, so determinism is checkable."""
    return hashlib.md5(np.asarray(p, dtype="float64").tobytes()).hexdigest()


def coefficient_table(fit: FitResult) -> list[tuple[str, float]]:
    """Standardised logistic coefficients, largest absolute value first."""
    model = fit.estimator.named_steps["model"]
    pairs = list(zip(fit.feature_names, model.coef_[0], strict=True))
    return sorted(pairs, key=lambda row: abs(row[1]), reverse=True)


def feature_importance(fit: FitResult) -> list[tuple[str, float]]:
    """LightGBM split-gain importance, largest first."""
    values = fit.estimator.booster_.feature_importance(importance_type="gain")
    pairs = list(zip(fit.feature_names, (float(v) for v in values), strict=True))
    return sorted(pairs, key=lambda row: row[1], reverse=True)


def all_feature_columns(*, with_big_chance: bool) -> list[str]:
    """Re-exported for `persist.model_version`, which digests the feature set."""
    return feature_columns(with_big_chance=with_big_chance)
