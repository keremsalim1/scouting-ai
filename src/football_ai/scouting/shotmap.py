"""Shot map over the attacking half, drawn straight from OpenPlay coordinates.

**No coordinate conversion happens here, and that is the point.** OpenPlay
stores 0-100 on both axes with every team attacking x=100 (CLAUDE.md, day 1),
which is exactly mplsoccer's `opta` pitch. Converting to metres first - or
reaching for a `statsbomb` pitch because that is the common example - would
put every shot in the wrong place, and a shot map is the one artefact where
that error is invisible in the numbers and obvious to a scout.

Day 15's "attacking direction correct" criterion therefore reduces to two
checkable facts rather than a judgement about the picture: the pitch is the
0-100 one, and x=100 (the goal) is the top edge of a vertical half pitch.
The season's mean shot x is 85.3, so a map whose goal sat at the bottom
would show every shot crowded on the far edge.

Encoding:

- size is xG, so a 0.02 half-chance cannot look like a 0.6 one;
- goals are filled, everything else is hollow - colour alone would fail for
  the ~8% of readers with red-green colour vision deficiency;
- penalties are drawn as a separate marker because every other number in
  this module excludes them, and a cluster of 0.76s on the spot would
  otherwise read as open-play volume.
"""

from __future__ import annotations

from matplotlib.figure import Figure
from mplsoccer import VerticalPitch

from football_ai.scouting.xg import Shot, XgAnalysis

# The pitch specification OpenPlay's coordinates already are. Named rather
# than inlined so the db test can assert on it.
PITCH_TYPE = "opta"

# Marker area in points^2 for a given xG. A floor is needed because xG=0.01
# shots exist and a zero-area marker is an invisible shot, which is a
# different claim than a small one.
_MIN_AREA = 25.0
_MAX_AREA = 600.0

# Penalties are drawn at one size, see `plot_shotmap`.
_PENALTY_AREA = 90.0

# Shots below this x never happen often enough to matter (the 1st percentile
# of the season is ~60) but a long-range effort must not be clipped away, so
# the half pitch is padded rather than cropped to the data.
_HALF_PITCH_MIN_X = 50.0


def marker_area(xg: float | None) -> float:
    """Marker area from xG, with unknown xG drawn at the floor.

    A shot whose xG is missing (56 in the season) is still a shot and still
    belongs on the map; drawing it at the minimum size says "we do not know
    how good it was" without inventing a value for it.
    """
    if xg is None:
        return _MIN_AREA
    return _MIN_AREA + (_MAX_AREA - _MIN_AREA) * max(0.0, min(1.0, xg))


def plot_shotmap(analysis: XgAnalysis, *, include_penalties: bool = True) -> Figure:
    """Draw one player-season's shots on the attacking half.

    Takes the whole analysis rather than a bare shot list so the title can
    carry the sample it is drawn from - a shot map without the shot count is
    the same mistake as a percentile without its comparison group.
    """
    pitch = VerticalPitch(
        pitch_type=PITCH_TYPE,
        half=True,
        pad_bottom=-10,
        goal_type="box",
        line_color="#53565b",
        pitch_color="none",
    )
    fig, ax = pitch.draw(figsize=(7, 6.5))

    open_play = [s for s in analysis.shots if not s.is_penalty]
    penalties = [s for s in analysis.shots if s.is_penalty]

    # (shots, marker, face, edge, label, fixed area or None, zorder)
    groups: list[tuple[list[Shot], str, str, str, str, float | None, int]] = []
    if include_penalties and penalties:
        # Fixed size, drawn underneath: a penalty's xG is a constant, so
        # scaling its marker encodes nothing and a cluster of 0.76s on the
        # spot buries the open-play shots this module's totals are about.
        groups.append((penalties, "s", "none", "#9aa0a6", "Penaltı", _PENALTY_AREA, 1))
    groups += [
        ([s for s in open_play if not s.is_goal], "o", "none", "#53565b", "Gol olmadı", None, 2),
        ([s for s in open_play if s.is_goal], "o", "#d62728", "#7f1114", "Gol", None, 3),
    ]

    drawn = 0
    for shots, marker, face, edge, label, area, zorder in groups:
        if not shots:
            continue
        drawn += 1
        pitch.scatter(
            [s.x for s in shots],
            [s.y for s in shots],
            s=[area or marker_area(s.xg) for s in shots],
            marker=marker,
            c=face,
            edgecolors=edge,
            linewidth=1.1,
            alpha=0.85,
            label=f"{label} ({len(shots)})",
            zorder=zorder,
            ax=ax,
        )

    totals = analysis.totals
    npxg_per_shot = f"{totals.npxg_per_shot:.3f}" if totals.npxg_per_shot is not None else "—"
    ax.set_title(
        f"{analysis.player} — {analysis.comp_name} {analysis.season_label}\n"
        f"{totals.non_penalty_shots} penaltı dışı şut · npxG {totals.npxg:.2f} · "
        f"npxG/şut {npxg_per_shot} · {totals.non_penalty_goals} gol",
        fontsize=11,
        pad=12,
    )
    if drawn:
        ax.legend(loc="lower left", fontsize=8, framealpha=0.0, labelspacing=0.9)
    else:
        # An empty pitch with no caption reads as a rendering failure. Saying
        # it is empty is the same rule the report follows for missing
        # sections: nothing goes quietly blank.
        ax.text(
            50,
            75,
            "Bu oyuncu-sezonda kayıtlı şut yok",
            ha="center",
            va="center",
            fontsize=10,
            color="#53565b",
        )
    fig.text(
        0.5,
        0.02,
        "İşaretçi boyutu xG · dolu = gol · kale üstte (her takım x=100'e hücum eder) · "
        "veri: openplay (Noah Bair)",
        ha="center",
        fontsize=7.5,
        color="#53565b",
    )
    return fig


def shot_extent(shots: list[Shot]) -> tuple[float, float]:
    """(min x, max x) of the given shots; used by the direction check."""
    if not shots:
        return (_HALF_PITCH_MIN_X, _HALF_PITCH_MIN_X)
    xs = [s.x for s in shots]
    return (min(xs), max(xs))


__all__ = ["PITCH_TYPE", "marker_area", "plot_shotmap", "shot_extent"]
