"""Day 18 — the calibration curve.

This module had no tests at all in the plan's first draft, which the test
review caught. The curve is not decoration: `docs/PLAN.md`'s day-18 acceptance
criterion 2 *is* "kalibrasyon eğrisi çizili", so a broken plot is a missed
acceptance criterion.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from football_ai.ml.xg.compare import score_model
from football_ai.ml.xg.plots import calibration_plot


@pytest.fixture
def scores():
    rng = np.random.default_rng(0)
    out = []
    for name, shift in (("lightgbm", 0.0), ("logistic", 0.03), ("openplay", 0.06)):
        prob = np.clip(rng.uniform(0.02, 0.5, 600) + shift, 0.001, 0.999)
        truth = (rng.uniform(size=600) < prob).astype(int)
        out.append(
            score_model(
                name,
                truth,
                prob,
                edges=None,
                calibrated=False,
                calibrator_method=None,
                n_resamples=5,
            )
        )
    return out


def test_calibration_plot_writes_a_real_file(tmp_path: Path, scores: list) -> None:
    out = calibration_plot(scores, tmp_path / "calibration.png")
    assert out.exists()
    assert out.stat().st_size > 1_000


def test_calibration_plot_draws_one_line_per_model(tmp_path: Path, scores: list) -> None:
    figure = calibration_plot(scores, tmp_path / "c.png", return_figure=True)
    # One line per model plus the perfect-calibration diagonal.
    assert len(figure.axes[0].get_lines()) >= len(scores) + 1


def test_calibration_plot_labels_every_model(tmp_path: Path, scores: list) -> None:
    figure = calibration_plot(scores, tmp_path / "c.png", return_figure=True)
    labels = {text.get_text() for text in figure.axes[0].get_legend().get_texts()}
    for score in scores:
        assert score.name in labels


def test_calibration_plot_creates_its_parent_directory(tmp_path: Path, scores: list) -> None:
    out = calibration_plot(scores, tmp_path / "nested" / "deeper" / "calibration.png")
    assert out.exists()
