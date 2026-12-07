"""Position-to-radar-category map: pure, no DB."""

from __future__ import annotations

from football_ai.scouting.categories import (
    POSITION_CATEGORIES,
    UNKNOWN_POSITION_CATEGORIES,
    radar_categories,
)

POSITION_GROUPS = {"GK", "CB", "FB", "DM", "CM", "AM", "W", "FW"}
VALID_CATEGORIES = {
    "shooting",
    "creation",
    "passing",
    "progression",
    "defending",
    "duels",
    "discipline",
    "goalkeeping",
}


def test_all_position_groups_present():
    assert set(POSITION_CATEGORIES.keys()) == POSITION_GROUPS


def test_no_category_is_discipline():
    for cats in POSITION_CATEGORIES.values():
        assert "discipline" not in cats


def test_categories_are_known_and_nonempty():
    for cats in POSITION_CATEGORIES.values():
        assert cats
        assert set(cats) <= VALID_CATEGORIES


def test_an_unknown_position_group_falls_back_instead_of_raising():
    """`UNK` is a real value in `player_season`, not a hypothetical.

    130 player-seasons carry it, and indexing the mapping raised
    `KeyError: 'UNK'` - which made `player_profile` and the profile endpoint
    fail with a 500 for every one of them instead of degrading.
    """
    assert radar_categories("UNK") == UNKNOWN_POSITION_CATEGORIES
    assert radar_categories("") == UNKNOWN_POSITION_CATEGORIES


def test_the_fallback_is_every_category_except_discipline():
    # Not a guessed role: the role is exactly what is not known. Narrowing
    # would print a role-specific axis set for a player with no known role.
    assert set(UNKNOWN_POSITION_CATEGORIES) == VALID_CATEGORIES - {"discipline"}
    # mplsoccer's Radar refuses fewer than 3 axes (day 7).
    assert len(UNKNOWN_POSITION_CATEGORIES) >= 3


def test_a_known_group_still_gets_its_own_axes():
    for group, cats in POSITION_CATEGORIES.items():
        assert radar_categories(group) == cats
