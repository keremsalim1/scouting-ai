"""Day 18 — the fits: logistic, LightGBM, two variants, recency ablation.

Determinism is asserted, not hoped for. The spec's first draft rejected
LightGBM's `deterministic` / `force_row_wise` / fixed-thread settings *and*
claimed bit-identical predictions; those two positions cannot both hold,
because LightGBM's histogram construction is thread-sensitive. The flags are
on and they are declared, which is what `test_determinism_params_are_declared`
pins.

`TEST_GRID` exists so the suite does not fit the full grid twice per pipeline
test. The real run uses `GRID`.
"""

from __future__ import annotations

import numpy as np

from football_ai.ml.xg.data import RECENCY_SEASONS
from football_ai.ml.xg.models import (
    DETERMINISM_PARAMS,
    GRID,
    TEST_GRID,
    coefficient_table,
    feature_importance,
    fit_baseline_rate,
    fit_lightgbm,
    fit_logistic,
    predict,
    prediction_digest,
)


def test_baseline_rate_predicts_the_train_goal_rate(small_split) -> None:
    fit = fit_baseline_rate(small_split)
    assert np.allclose(predict(fit, small_split.test), small_split.train["is_goal"].mean())


def test_logistic_fit_is_deterministic(small_split) -> None:
    def once() -> str:
        return prediction_digest(
            predict(fit_logistic(small_split, with_big_chance=False), small_split.test)
        )

    assert once() == once()


def test_lightgbm_fit_is_deterministic(small_split) -> None:
    def once() -> str:
        return prediction_digest(
            predict(
                fit_lightgbm(small_split, with_big_chance=False, grid=TEST_GRID),
                small_split.test,
            )
        )

    assert once() == once()


def test_determinism_params_are_declared_not_implied() -> None:
    assert DETERMINISM_PARAMS["deterministic"] is True
    assert DETERMINISM_PARAMS["force_row_wise"] is True
    assert DETERMINISM_PARAMS["num_threads"] >= 1


def test_variants_differ_by_one_feature(small_split) -> None:
    with_bc = fit_logistic(small_split, with_big_chance=True)
    without = fit_logistic(small_split, with_big_chance=False)
    assert with_bc.n_features == without.n_features + 1
    assert with_bc.variant != without.variant


def test_recency_fit_trains_on_fewer_seasons(small_split) -> None:
    full = fit_lightgbm(small_split, with_big_chance=False, grid=TEST_GRID)
    recent = fit_lightgbm(
        small_split, with_big_chance=False, seasons=RECENCY_SEASONS, grid=TEST_GRID
    )
    assert set(recent.train_seasons) < set(full.train_seasons)
    assert set(recent.train_seasons) == set(RECENCY_SEASONS)


def test_predictions_are_probabilities(small_split) -> None:
    for fit in (
        fit_baseline_rate(small_split),
        fit_logistic(small_split, with_big_chance=False),
        fit_lightgbm(small_split, with_big_chance=False, grid=TEST_GRID),
    ):
        p = predict(fit, small_split.test)
        assert ((p >= 0) & (p <= 1)).all()
        assert p.size == len(small_split.test)


def test_weighted_fit_is_marked_diagnostic(small_split) -> None:
    # Rebalancing damages calibration, which is the day's headline metric, so
    # this fit exists only to measure the harm.
    fit = fit_lightgbm(small_split, with_big_chance=False, class_weight="balanced", grid=TEST_GRID)
    assert fit.is_diagnostic
    assert not fit_lightgbm(small_split, with_big_chance=False, grid=TEST_GRID).is_diagnostic


def test_grid_selection_picks_the_better_candidate(small_split) -> None:
    # A deliberately crippled candidate must lose. If selection took the first
    # entry instead of reading the selection season, this would fail.
    grid = ({"n_estimators": 1, "num_leaves": 2}, {"n_estimators": 60, "num_leaves": 15})
    fit = fit_lightgbm(small_split, with_big_chance=False, grid=grid)
    assert fit.params["n_estimators"] == 60


def test_grid_is_declared_and_non_empty() -> None:
    # The report prints GRID, so "we tuned it" is checkable.
    assert len(GRID) >= 2
    assert all("n_estimators" in candidate for candidate in GRID)


def test_logistic_coefficients_are_exposed_for_the_report(small_split) -> None:
    fit = fit_logistic(small_split, with_big_chance=False)
    rows = coefficient_table(fit)
    assert len(rows) == fit.n_features
    assert all(isinstance(name, str) for name, _ in rows)


def test_lightgbm_importances_are_exposed_for_the_report(small_split) -> None:
    # Reported alongside the coefficients: the feature set is near-collinear,
    # so the linear coefficients are not individually readable.
    fit = fit_lightgbm(small_split, with_big_chance=False, grid=TEST_GRID)
    rows = feature_importance(fit)
    assert len(rows) == fit.n_features


def test_fit_records_its_own_params(small_split) -> None:
    fit = fit_logistic(small_split, with_big_chance=False)
    # Regularisation is declared, not left to sklearn's defaults. The names
    # track the current API: `penalty` was deprecated in sklearn 1.8.
    assert "l1_ratio" in fit.params and "C" in fit.params
