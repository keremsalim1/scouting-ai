"""Prices are dated: the same tokens cost different amounts on different days."""

from __future__ import annotations

from datetime import date

import pytest

from football_ai.pricing import cost_usd

FLASH = "gemini/gemini-3.8-flash"


@pytest.mark.parametrize("model", [FLASH, "gemini/gemini-3.6-flash", "gemini/gemini-3.5-flash"])
def test_flash_price_doubles_on_new_years_day(model: str) -> None:
    assert cost_usd(model, 1_000_000, 0, on=date(2026, 12, 31)) == 0.75
    assert cost_usd(model, 1_000_000, 0, on=date(2027, 1, 1)) == 1.50
    assert cost_usd(model, 0, 1_000_000, on=date(2027, 1, 1)) == 7.50


def test_a_model_without_dated_changes_keeps_its_price() -> None:
    lite = "gemini/gemini-3.1-flash-lite"
    assert cost_usd(lite, 1_000_000, 0, on=date(2030, 1, 1)) == 0.30


def test_an_unlisted_model_has_no_cost() -> None:
    assert cost_usd("nobody/unknown", 10, 10, on=date(2027, 1, 1)) is None


def test_the_default_date_is_today() -> None:
    assert cost_usd(FLASH, 1000, 1000) == cost_usd(FLASH, 1000, 1000, on=date.today())
