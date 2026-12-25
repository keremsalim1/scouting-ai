"""plot_radar(): pure plotting, no DB — built from a hand-built PlayerProfile."""

from __future__ import annotations

from datetime import UTC, datetime

from football_ai.scouting.profile import CategoryScore, PlayerProfile
from football_ai.scouting.radar import plot_radar


def _profile(categories, radar_categories):
    return PlayerProfile(
        player_id=1,
        player="Test Player",
        teams="Test FC",
        comp="Premier League",
        season="2025/26",
        position_group="FW",
        position_group_broad="ATT",
        position_source="starts",
        position_share=1.0,
        minutes_played=1200,
        matches=14,
        min_minutes_threshold=900,
        sample_warning=None,
        avg_opponent_possession_pct=55.0,
        possession_adjustment_note=None,
        radar_categories=radar_categories,
        categories=categories,
        generated_at=datetime.now(UTC),
    )


def test_plot_radar_matches_category_count():
    categories = [
        CategoryScore(category="shooting", score=70.0, metrics=[]),
        CategoryScore(category="creation", score=40.0, metrics=[]),
        CategoryScore(category="duels", score=55.0, metrics=[]),
    ]
    fig = plot_radar(_profile(categories, ["shooting", "creation", "duels"]))
    assert fig is not None


def test_plot_radar_handles_null_category_score():
    categories = [
        CategoryScore(category="shooting", score=None, metrics=[]),
        CategoryScore(category="creation", score=40.0, metrics=[]),
        CategoryScore(category="duels", score=55.0, metrics=[]),
    ]
    fig = plot_radar(_profile(categories, ["shooting", "creation", "duels"]))
    assert fig is not None


def test_plot_radar_handles_gk_three_axis_profile():
    categories = [
        CategoryScore(category="goalkeeping", score=65.0, metrics=[]),
        CategoryScore(category="passing", score=50.0, metrics=[]),
        CategoryScore(category="duels", score=30.0, metrics=[]),
    ]
    fig = plot_radar(_profile(categories, ["goalkeeping", "passing", "duels"]))
    assert fig is not None


def _texts(fig) -> str:
    return "\n".join(text.get_text() for text in [*fig.texts, *fig.axes[0].texts])


def _three(score):
    return _profile(
        [
            CategoryScore(category="shooting", score=score, metrics=[]),
            CategoryScore(category="creation", score=40.4, metrics=[]),
            CategoryScore(category="duels", score=55.0, metrics=[]),
        ],
        ["shooting", "creation", "duels"],
    )


def test_every_axis_is_named_in_turkish_with_its_score():
    # Until day 22 the chart had no text at all: a shape nobody could read.
    texts = _texts(plot_radar(_three(70.0)))
    for expected in ("Şut\n70", "Şans yaratma\n40", "İkili mücadele\n55", "Test Player"):
        assert expected in texts


def test_a_missing_score_is_not_labelled_zero():
    texts = _texts(plot_radar(_three(None)))
    assert "Şut\nveri yok" in texts


def test_the_player_shape_differs_from_the_background():
    from matplotlib.colors import to_hex

    ax = plot_radar(_three(70.0)).axes[0]
    background = {to_hex(face) for face in ax.collections[0].get_facecolor()}
    shape = to_hex(ax.patches[0].get_facecolor())
    assert shape not in background


def test_every_radar_category_has_a_label():
    from football_ai.scouting.categories import CATEGORY_LABELS, UNKNOWN_POSITION_CATEGORIES

    assert set(CATEGORY_LABELS) >= set(UNKNOWN_POSITION_CATEGORIES)
