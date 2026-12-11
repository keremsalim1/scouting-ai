"""The calibration curve.

`docs/PLAN.md`'s day-18 acceptance criterion 2 is "kalibrasyon eğrisi çizili",
so this file is not decoration -- it is half of a criterion. The curve is
committed to the repository alongside the markdown report, for the reason
`.gitignore` already records for day 15's two shot maps: a reader checks the
claim against the picture, and a picture only the author ever saw is not
evidence.

The numbers behind it are in the report's per-bin table, so the plot never
becomes the only place a number lives.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import matplotlib.pyplot as plt

if TYPE_CHECKING:  # pragma: no cover - typing only
    from collections.abc import Sequence
    from pathlib import Path

    from matplotlib.figure import Figure

    from football_ai.ml.xg.compare import ModelScore

FIGSIZE: tuple[float, float] = (7.0, 7.0)


def calibration_plot(
    scores: Sequence[ModelScore],
    path: Path,
    *,
    return_figure: bool = False,
) -> Path | Figure:
    """Draw observed vs predicted for every model, plus the perfect diagonal."""
    figure, axes = plt.subplots(figsize=FIGSIZE)

    axes.plot([0, 1], [0, 1], linestyle="--", linewidth=1, color="grey", label="mükemmel")

    for score in scores:
        bins = score.calibration.bins
        predicted = [b.mean_predicted for b in bins]
        observed = [b.observed_goals / b.n for b in bins]
        axes.plot(predicted, observed, marker="o", markersize=4, label=score.name)

    upper = max([b.mean_predicted for score in scores for b in score.calibration.bins] or [1.0])
    limit = min(1.0, max(0.1, upper * 1.15))
    axes.set_xlim(0, limit)
    axes.set_ylim(0, limit)
    axes.set_xlabel("Tahmin edilen gol olasılığı")
    axes.set_ylabel("Gözlenen gol oranı")
    axes.set_title("Kalibrasyon eğrisi — 2025/26 test sezonu")
    axes.legend(loc="upper left")
    axes.grid(visible=True, alpha=0.3)
    figure.tight_layout()

    if return_figure:
        return figure

    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=130)
    plt.close(figure)
    return path
