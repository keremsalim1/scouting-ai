"""The shared numeric reading: two conventions, rounding in one direction."""

from __future__ import annotations

from football_ai.numbers import (
    decimals,
    interpretations,
    number_tokens,
    supports,
    unsupported_tokens,
)


def test_both_decimal_conventions_are_read() -> None:
    assert interpretations("0,55") == [0.55, 55.0]
    assert interpretations("0.55") == [0.55, 55.0]


def test_a_grouped_thousand_is_one_token_not_three() -> None:
    assert number_tokens("3.410 dakika ve 35 maç") == ["3.410", "35"]
    assert 3410.0 in interpretations("3.410")


def test_rounding_is_allowed_in_the_direction_the_prose_chose() -> None:
    assert supports("0,6", {0.55})
    assert supports("1", {0.55})
    assert not supports("0,65", {0.55})


def test_truncation_counts_as_shortening_not_as_invention() -> None:
    # A real answer wrote "28.23%" for a tool value of 28.235294...; a
    # rounding-only rule rejects it (28.24) while accepting 0.6 for 0.55,
    # which is policing arithmetic style rather than provenance.
    assert supports("28.23", {28.235294117647058})
    assert supports("28.24", {28.235294117647058})
    assert not supports("28.25", {28.235294117647058})


def test_decimals_counts_only_a_trailing_fraction() -> None:
    assert decimals("0,55") == 2
    assert decimals("3.410") == 3  # read as three decimals and as the integer 3410
    assert decimals("27") == 0


def test_small_integers_get_no_exemption() -> None:
    # Day 14's decision, kept: a missed fabrication costs the project's one
    # rule, a false flag costs a line in a report.
    assert unsupported_tokens("5 gol attı", {27.0}) == ["5"]


def test_each_unsupported_token_is_reported_once() -> None:
    assert unsupported_tokens("9 gol, 9 asist", set()) == ["9"]
