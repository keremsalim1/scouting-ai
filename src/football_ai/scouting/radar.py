"""Radar plot over a player's position-relevant categories.

Axis count comes entirely from `profile.radar_categories` — never hardcoded
— because it varies by position (GK: 3 categories, FB: 5).

Every mark gets an explicit colour. mplsoccer's defaults paint the rings and
the player's shape the same blue and write no text, and until day 22 that is
what this chart showed.
"""

from __future__ import annotations

from math import cos, pi, sin

from matplotlib.figure import Figure
from mplsoccer import Radar

from football_ai.naming import season_label
from football_ai.scouting.categories import CATEGORY_LABELS
from football_ai.scouting.profile import PlayerProfile

# The outer ring is at 5: a centre circle of 1 and four rings of 1.
_LABEL_RADIUS = 5.9

_SURFACE = "#fcfcfb"
_BAND = "#f0efec"
_GRID = "#d5d4cf"
_SHAPE = "#2a78d6"
_INK = "#0b0b0b"
_INK_MUTED = "#52514e"


def _axis_label(category: str, score: float | None) -> str:
    # The shape has to put a missing score somewhere and uses 0; the label is
    # what stops that from reading as "scored zero".
    shown = "veri yok" if score is None else f"{score:.0f}"
    return f"{CATEGORY_LABELS.get(category, category)}\n{shown}"


def plot_radar(profile: PlayerProfile) -> Figure:
    scores_by_category = {cat.category: cat.score for cat in profile.categories}
    scores = [scores_by_category.get(category) for category in profile.radar_categories]
    labels = [
        _axis_label(category, score)
        for category, score in zip(profile.radar_categories, scores, strict=True)
    ]

    radar = Radar(labels, min_range=[0] * len(labels), max_range=[100] * len(labels))
    fig, ax = radar.setup_axis(facecolor=_SURFACE, figsize=(8, 5.8))
    fig.set_facecolor(_SURFACE)
    radar.draw_circles(ax=ax, facecolor=_BAND, edgecolor=_GRID, linewidth=1)
    _, _, vertices = radar.draw_radar(
        [score or 0.0 for score in scores],
        ax=ax,
        kwargs_radar={"facecolor": _SHAPE, "alpha": 0.45, "edgecolor": _SHAPE, "linewidth": 2},
        kwargs_rings={"facecolor": "none", "edgecolor": _SURFACE, "linewidth": 1},
    )
    ax.scatter(
        vertices[:, 0], vertices[:, 1], s=70, color=_SHAPE, edgecolors=_SURFACE, lw=2, zorder=3
    )
    # Placed by hand: `draw_param_labels` turns each label to follow the circle,
    # which leaves the side axes to be read vertically.
    for index, label in enumerate(labels):
        angle = 2 * pi * index / len(labels)
        x, y = sin(angle), cos(angle)
        side = "center" if abs(x) < 0.1 else "left" if x > 0 else "right"
        ax.text(
            x * _LABEL_RADIUS,
            y * _LABEL_RADIUS,
            label,
            ha=side,
            va="center",
            fontsize=13,
            color=_INK,
        )
    ax.set(xlim=(-9.5, 9.5), ylim=(-6.8, 6.8))

    fig.suptitle(
        f"{profile.player} — {profile.teams} ({season_label(profile.season)})",
        y=1.05,
        fontsize=16,
        color=_INK,
    )
    fig.text(
        0.5,
        -0.05,
        "Kategori başına ortalama yüzdelik: iç daire 0, dış halka 100.\n"
        "50 = karşılaştırma grubunun ortası.",
        ha="center",
        fontsize=11,
        color=_INK_MUTED,
    )
    return fig
