"""Display names to stored codes, and back.

This module exists because of a real failure found while writing the day 12
end-to-end tests: the API was built assuming `comp = 'Premier League'` and
`season = '2025/26'`, which is what humans write, while the loaded data holds
`eng` and `2526`. Every scouting request silently matched zero rows and came
back as "no such player". The exact silent-empty-answer trap day 5 documents.
"""

from __future__ import annotations

import pytest

from football_ai.api.naming import (
    COMP_NAMES,
    UnknownCompetitionError,
    UnknownSeasonError,
    comp_name,
    normalize_comp,
    normalize_season,
    season_label,
)


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("eng", "eng"),
        ("Premier League", "eng"),
        ("premier league", "eng"),
        ("PREMIER LEAGUE", "eng"),
        ("  Premier League  ", "eng"),
        ("PL", "eng"),
        ("epl", "eng"),
        ("La Liga", "esp"),
        ("laliga", "esp"),
        ("esp", "esp"),
        ("Serie A", "ita"),
        ("seriea", "ita"),
        ("ita", "ita"),
    ],
)
def test_competition_forms_all_normalize(given: str, expected: str) -> None:
    assert normalize_comp(given) == expected


def test_unknown_competition_is_refused_and_lists_the_options() -> None:
    with pytest.raises(UnknownCompetitionError) as excinfo:
        normalize_comp("Bundesliga")
    message = str(excinfo.value)
    # The dataset is three leagues (CLAUDE.md). Saying which three turns a
    # dead end into a next step.
    assert "eng" in message
    assert "Serie A" in message


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("2526", "2526"),
        ("2025/26", "2526"),
        ("2025-26", "2526"),
        ("2025_26", "2526"),
        ("202526", "2526"),
        ("20252026", "2526"),
        (" 2025/26 ", "2526"),
    ],
)
def test_season_forms_all_normalize(given: str, expected: str) -> None:
    assert normalize_season(given) == expected


@pytest.mark.parametrize("given", ["2025", "next season", "", "25/26/27", "20a5/26"])
def test_ambiguous_season_is_refused_not_guessed(given: str) -> None:
    # "2025" could mean either half of a season boundary. Picking one would be
    # inventing a fact about which data the answer describes.
    with pytest.raises(UnknownSeasonError):
        normalize_season(given)


def test_display_helpers_are_the_inverse() -> None:
    assert season_label("2526") == "2025/26"
    assert normalize_season(season_label("2526")) == "2526"
    for code, name in COMP_NAMES.items():
        assert comp_name(code) == name
        assert normalize_comp(name) == code


def test_unknown_code_passes_through_on_display() -> None:
    # A code the table does not know must still render: a report that crashes
    # is worse than a report that prints the raw code.
    assert comp_name("ger") == "ger"
    assert season_label("unknown") == "unknown"
