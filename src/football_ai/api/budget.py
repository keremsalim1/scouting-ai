"""A dollar limit on what one API process may spend on LLM calls.

The Streamlit page sends the shared API key on every visitor's behalf, so
during a public demo a stranger spends the owner's money. Day 19's rate limit
bounds requests, not dollars: 60 a minute is about $9 an hour of `/sql`.

The total lives in the process and resets with it. That is the unit the demo
has: `make demo-up` starts one, `make demo-down` ends it.

The check runs before a call and the cost is known only after it, so calls
already in flight finish and can carry the total slightly past the limit.
"""

from __future__ import annotations

import os
from math import isfinite
from threading import Lock

from football_ai.data.db import load_env
from football_ai.pricing import cost_usd

BUDGET_ENV = "LLM_BUDGET_USD"


class BudgetExceeded(RuntimeError):
    """The process has spent its limit."""


class UnpricedModel(RuntimeError):
    """A limit is set and this model's cost cannot be computed."""


class LlmBudget:
    def __init__(self, limit_usd: float | None = None) -> None:
        if limit_usd is not None and not (isfinite(limit_usd) and limit_usd > 0):
            raise ValueError(f"{BUDGET_ENV} must be a positive number of dollars")
        self.limit_usd = limit_usd
        self._spent = 0.0
        self._lock = Lock()

    @classmethod
    def from_env(cls) -> LlmBudget:
        load_env()
        raw = os.environ.get(BUDGET_ENV, "").strip()
        if not raw:
            return cls()
        try:
            limit = float(raw)
        except ValueError as exc:
            raise ValueError(f"{BUDGET_ENV} must be a positive number of dollars") from exc
        return cls(limit)

    @property
    def spent_usd(self) -> float:
        with self._lock:
            return self._spent

    def check(self, *models: str) -> None:
        """Refuse before spending. Does nothing when no limit is set."""
        if self.limit_usd is None:
            return
        for model in models:
            # Unknown cost would be added as nothing, and the limit would
            # never be reached.
            if cost_usd(model, 0, 0) is None:
                raise UnpricedModel(
                    f"{model} has no price in config/llm_pricing.yaml, so {BUDGET_ENV} "
                    "cannot be enforced for it"
                )
        if self.spent_usd >= self.limit_usd:
            raise BudgetExceeded(
                f"the LLM budget of ${self.limit_usd:.2f} for this session is spent"
            )

    def record(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        cost = cost_usd(model, prompt_tokens, completion_tokens)
        if cost is not None:
            with self._lock:
                self._spent += cost
