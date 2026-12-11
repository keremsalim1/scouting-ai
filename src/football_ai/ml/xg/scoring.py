"""Calibration-first scoring: sklearn primitives, ECE, bootstrap, calibrator.

Named `scoring`, not `metrics`: `football_ai.metrics` is this project's
metric-definition authority (it loads `config/metrics.yaml`) and
`evals/rag/metrics.py` already exists. A third `metrics` module would be a
readability tax in a codebase whose rule is one home per concept.

**What sklearn already provides, we call.** `log_loss` and `brier_score_loss`
are not reimplemented here: sklearn's `log_loss` already clips, measured at
36.04 for an exact-and-wrong 0/1 prediction rather than infinity. Writing our
own would mean testing our own arithmetic instead of using code that is already
correct. What sklearn does *not* provide is ECE and a bootstrap, so those are
here.

**Every `log_loss` call passes `labels=[0, 1]`.** Without it sklearn raises
`ValueError: y_true contains only one label (0)`, and a bootstrap resample of a
9.7%-positive population will be all-negative often enough to kill a run
mid-flight.

**Bin edges can be supplied from outside.** Letting each model derive its own
quantile edges measures them with different rulers: a sharper model gets
different bins, so the ECE numbers are not comparable. `run_pipeline` derives
one set of edges from the pooled test-season predictions and passes it to every
model. `shared_edges` records which happened, because a comparison table whose
rows used different bins must not look like one that did not.

**An empty bin is dropped, not counted as zero error.** It carries no evidence;
including it would dilute ECE toward zero and flatter every model equally.
`n_bins_effective` is reported separately from `n_bins_requested` because a
constant prediction vector silently collapses quantile binning to a single bin
-- measured, with no warning from sklearn.
"""

from __future__ import annotations

from collections.abc import Callable

import numpy as np
from pydantic import BaseModel
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.metrics import log_loss as _sk_log_loss

Metric = Callable[[np.ndarray, np.ndarray], float]

DEFAULT_N_BINS: int = 10
DEFAULT_STRATEGY: str = "quantile"
CALIBRATION_METHODS: tuple[str, ...] = ("isotonic", "platt")
_LOGIT_EPS: float = 1e-6


class Bin(BaseModel):
    """One calibration bin: what we predicted against what happened."""

    lower: float
    upper: float
    n: int
    observed_goals: int
    expected_goals: float
    mean_predicted: float


class CalibrationTable(BaseModel):
    """Per-bin observed vs expected, plus ECE as a single number."""

    bins: list[Bin]
    ece: float
    strategy: str
    n_bins_requested: int
    n_bins_effective: int
    shared_edges: bool


class Interval(BaseModel):
    """A point estimate with a bootstrap percentile interval."""

    point: float
    low: float
    high: float


def log_loss_score(y: np.ndarray, p: np.ndarray) -> float:
    """Log loss, with both labels declared so a single-class slice is scorable."""
    return float(_sk_log_loss(np.asarray(y), np.asarray(p), labels=[0, 1]))


def brier(y: np.ndarray, p: np.ndarray) -> float:
    """Brier score (mean squared error of the probability)."""
    return float(brier_score_loss(np.asarray(y), np.asarray(p)))


def bin_edges(
    p: np.ndarray, *, n_bins: int = DEFAULT_N_BINS, strategy: str = DEFAULT_STRATEGY
) -> np.ndarray:
    """Edges for `n_bins` bins over `p`; duplicates collapse, which is reported."""
    values = np.asarray(p, dtype=float)
    if strategy == "quantile":
        edges = np.quantile(values, np.linspace(0.0, 1.0, n_bins + 1))
    elif strategy == "uniform":
        edges = np.linspace(values.min(), values.max(), n_bins + 1)
    else:  # pragma: no cover - guarded by the caller's literal type
        raise ValueError(f"unknown binning strategy: {strategy}")
    edges = np.unique(edges)
    # A single distinct prediction yields one edge; widen it so digitize has an
    # interval to place rows in.
    if edges.size == 1:
        edges = np.array([edges[0], np.nextafter(edges[0], np.inf)])
    return edges


def calibration_table(
    y: np.ndarray,
    p: np.ndarray,
    *,
    edges: np.ndarray | None = None,
    n_bins: int = DEFAULT_N_BINS,
    strategy: str = DEFAULT_STRATEGY,
) -> CalibrationTable:
    """Bin predictions, compare observed against expected, and reduce to ECE."""
    truth = np.asarray(y, dtype=int)
    prob = np.asarray(p, dtype=float)
    shared = edges is not None
    cuts = bin_edges(prob, n_bins=n_bins, strategy=strategy) if edges is None else np.asarray(edges)

    # `right=True` with the first edge lowered keeps the minimum inside bin 1
    # instead of in a phantom bin 0.
    index = np.digitize(prob, cuts[1:-1], right=False)

    bins: list[Bin] = []
    total_gap = 0.0
    for slot in range(cuts.size - 1):
        mask = index == slot
        count = int(mask.sum())
        if count == 0:
            continue
        observed = int(truth[mask].sum())
        mean_pred = float(prob[mask].mean())
        bins.append(
            Bin(
                lower=float(cuts[slot]),
                upper=float(cuts[slot + 1]),
                n=count,
                observed_goals=observed,
                expected_goals=float(prob[mask].sum()),
                mean_predicted=mean_pred,
            )
        )
        total_gap += count * abs(mean_pred - observed / count)

    ece = total_gap / truth.size if truth.size else 0.0
    return CalibrationTable(
        bins=bins,
        ece=float(ece),
        strategy=strategy,
        n_bins_requested=n_bins,
        n_bins_effective=len(bins),
        shared_edges=shared,
    )


def bootstrap_interval(
    y: np.ndarray,
    p: np.ndarray,
    metric: Metric,
    *,
    n_resamples: int = 1000,
    seed: int = 0,
) -> Interval:
    """Percentile interval for `metric`, so "comparable" can mean something."""
    truth = np.asarray(y)
    prob = np.asarray(p)
    rng = np.random.default_rng(seed)
    size = truth.size
    draws = np.empty(n_resamples, dtype=float)
    for draw in range(n_resamples):
        idx = rng.integers(0, size, size)
        draws[draw] = metric(truth[idx], prob[idx])
    return Interval(
        point=float(metric(truth, prob)),
        low=float(np.percentile(draws, 2.5)),
        high=float(np.percentile(draws, 97.5)),
    )


class Calibrator:
    """A fitted probability-to-probability correction, with its method named."""

    def __init__(self, method: str, transform: Callable[[np.ndarray], np.ndarray]) -> None:
        self.method = method
        self._transform = transform

    def transform(self, p: np.ndarray) -> np.ndarray:
        return np.clip(self._transform(np.asarray(p, dtype=float)), 0.0, 1.0)


def fit_calibrator(y: np.ndarray, p: np.ndarray, *, method: str) -> Calibrator:
    """Fit a calibrator. Only ever called on the held-out calibration season."""
    if method not in CALIBRATION_METHODS:
        raise ValueError(
            f"unknown calibration method: {method}; expected one of {CALIBRATION_METHODS}"
        )
    truth = np.asarray(y, dtype=int)
    prob = np.asarray(p, dtype=float)

    if method == "isotonic":
        model = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0)
        model.fit(prob, truth)
        return Calibrator("isotonic", model.predict)

    clipped = np.clip(prob, _LOGIT_EPS, 1.0 - _LOGIT_EPS)
    logit = np.log(clipped / (1.0 - clipped)).reshape(-1, 1)
    model = LogisticRegression()
    model.fit(logit, truth)

    def _platt(values: np.ndarray) -> np.ndarray:
        safe = np.clip(values, _LOGIT_EPS, 1.0 - _LOGIT_EPS)
        return model.predict_proba(np.log(safe / (1.0 - safe)).reshape(-1, 1))[:, 1]

    return Calibrator("platt", _platt)


def choose_calibrator(y: np.ndarray, p: np.ndarray) -> Calibrator:
    """Pick the method with the lower ECE on the calibration season."""
    best: Calibrator | None = None
    best_ece = float("inf")
    for method in CALIBRATION_METHODS:
        candidate = fit_calibrator(y, p, method=method)
        ece = calibration_table(y, candidate.transform(p)).ece
        if ece < best_ece:
            best, best_ece = candidate, ece
    assert best is not None
    return best
