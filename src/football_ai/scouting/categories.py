"""Which metrics.yaml categories a radar shows for each position group.

`discipline` is never included: it penalizes a player for cards, which is
not a scouting-relevant skill axis. The mapping itself is a football-logic
default (see docs/superpowers/specs/2026-11-18-day7-player-profile-design.md),
not derived from data, so it lives here as a plain constant rather than in
config/metrics.yaml, which is validated against the actual metric set.

GK carries three categories, not the two in the original design sketch:
mplsoccer's `Radar` refuses fewer than 3 axes, and "duels" (aerial
contests, fouls won, miscontrols, dispossessed) is meaningful for a
keeper too, so it fills the slot rather than an arbitrary filler.
"""

from __future__ import annotations

from itertools import chain

POSITION_CATEGORIES: dict[str, tuple[str, ...]] = {
    "GK": ("goalkeeping", "passing", "duels"),
    "CB": ("defending", "duels", "passing", "progression"),
    "FB": ("defending", "duels", "passing", "progression", "creation"),
    "DM": ("defending", "duels", "passing", "progression"),
    "CM": ("passing", "progression", "creation", "defending"),
    "AM": ("creation", "passing", "shooting", "progression"),
    "W": ("creation", "shooting", "duels", "progression"),
    "FW": ("shooting", "creation", "duels"),
}

# What a reader sees on the chart; the keys stay English everywhere else.
CATEGORY_LABELS: dict[str, str] = {
    "goalkeeping": "Kalecilik",
    "defending": "Savunma",
    "duels": "İkili mücadele",
    "passing": "Pas",
    "progression": "Top ilerletme",
    "creation": "Şans yaratma",
    "shooting": "Şut",
}

# Day 3 assigns `position_group = 'UNK'` when no starting position can be
# determined: 130 player-seasons, all `position_source = 'unknown'`, none over
# 231 minutes. Indexing the mapping directly raised `KeyError: 'UNK'` for all
# of them, which meant `player_profile` - and therefore
# `GET /players/{id}/profile` - crashed with a 500 rather than degrading. Day
# 14's report measurement found it by building a report for a stratified
# sample of every (position group x qualified) cell instead of one player.
#
# The fallback is every category except `discipline`, the same exclusion the
# mapping above makes. Narrowing to a guessed role would print a role-specific
# axis set for a player whose role is precisely what is not known; showing
# everything measured, next to `position_source = 'unknown'`, says what is
# actually true.
UNKNOWN_POSITION_CATEGORIES: tuple[str, ...] = tuple(
    sorted(set(chain.from_iterable(POSITION_CATEGORIES.values())))
)


def radar_categories(position_group: str) -> tuple[str, ...]:
    """The categories to report for a position group, never a KeyError."""
    return POSITION_CATEGORIES.get(position_group, UNKNOWN_POSITION_CATEGORIES)
