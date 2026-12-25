"""Provider prices, read from `config/llm_pricing.yaml`.

Prices are data, not constants: Gemini Flash input doubles on 2027-01-01,
which is inside this project's calendar. Keeping them in a dated file is what
makes a cost figure in a report checkable later - and reports from day 6 and
day 16 have to quote the same table, or two runs of the same model cost two
different amounts on paper.

Token counts always come from the provider's own usage block. Only the
multiplication happens here, and a model missing from the file reports tokens
with no cost rather than a guess.

A model may carry `changes`: later prices with the day they start. The price
for a call is the one in force on its date, which defaults to today.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import yaml

from football_ai.data.db import REPO_ROOT

PRICING_PATH = REPO_ROOT / "config" / "llm_pricing.yaml"


def _load() -> dict[str, Any]:
    if not PRICING_PATH.exists():  # pragma: no cover - the file ships with the repo
        return {"as_of": "unknown", "models": {}}
    return yaml.safe_load(PRICING_PATH.read_text(encoding="utf-8"))


PRICING: dict[str, Any] = _load()


def as_of() -> str:
    return str(PRICING.get("as_of", "unknown"))


def _prices_on(entry: dict[str, Any], day: date) -> dict[str, Any]:
    """The latest dated change already in force, else the base price."""
    started = [change for change in entry.get("changes") or [] if change["from"] <= day]
    return max(started, key=lambda change: change["from"]) if started else entry


def cost_usd(
    model: str, prompt_tokens: int, completion_tokens: int, *, on: date | None = None
) -> float | None:
    """USD for this many tokens, or None when the model has no listed price."""
    entry = (PRICING.get("models") or {}).get(model)
    if not entry:
        return None
    prices = _prices_on(entry, on or date.today())
    return (
        prompt_tokens * float(prices["input"]) + completion_tokens * float(prices["output"])
    ) / 1_000_000
