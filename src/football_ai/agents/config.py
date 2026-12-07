"""Load and validate config/agent.yaml.

Validated on load for the same reason rag.yaml is: every failure mode here is
silent. A `max_steps` of 0 makes the agent answer every question with "step
limit reached", a `max_tool_chars` of 50 truncates every profile into a
plausible-looking fragment, and a `methodology_mode` typo would fall through
to a mode whose abstention day 10 measured as unreliable.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from football_ai.data.db import REPO_ROOT
from football_ai.rag.config import VALID_MODES
from football_ai.scouting.similarity import WEIGHTINGS

AGENT_CONFIG_PATH = REPO_ROOT / "config" / "agent.yaml"

_POSITIVE_INTS = (
    "max_steps",
    "max_calls_per_step",
    "similar_default_n",
    "max_sql_rows",
    "max_tool_chars",
)


@dataclass(frozen=True)
class AgentConfig:
    version: int
    max_steps: int
    max_calls_per_step: int
    similar_default_n: int
    similar_weighting: str
    methodology_mode: str
    max_sql_rows: int
    max_tool_chars: int


def _require(mapping: dict[str, Any], key: str) -> Any:
    if key not in mapping:
        msg = f"agent.yaml: missing required field {key!r}"
        raise ValueError(msg)
    return mapping[key]


def parse(raw: dict[str, Any]) -> AgentConfig:
    values: dict[str, Any] = {"version": int(_require(raw, "version"))}

    for key in _POSITIVE_INTS:
        value = _require(raw, key)
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            msg = f"agent.yaml: {key} must be a positive integer, got {value!r}"
            raise ValueError(msg)
        values[key] = value

    weighting = _require(raw, "similar_weighting")
    if weighting not in WEIGHTINGS:
        msg = (
            f"agent.yaml: similar_weighting must be one of {sorted(WEIGHTINGS)}, got {weighting!r}"
        )
        raise ValueError(msg)
    values["similar_weighting"] = weighting

    mode = _require(raw, "methodology_mode")
    if mode not in VALID_MODES:
        msg = f"agent.yaml: methodology_mode must be one of {sorted(VALID_MODES)}, got {mode!r}"
        raise ValueError(msg)
    values["methodology_mode"] = mode

    # A profile is ~3 KB of JSON. A budget under that would truncate every
    # profile the agent reads, and a truncated metric table is worse than no
    # metric table: the numbers that survive look complete.
    if values["max_tool_chars"] < 2000:
        msg = (
            f"agent.yaml: max_tool_chars ({values['max_tool_chars']}) is below 2000; "
            "a single player profile does not fit, so every profile would arrive truncated"
        )
        raise ValueError(msg)

    return AgentConfig(**values)


def load(path: Path = AGENT_CONFIG_PATH) -> AgentConfig:
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")))
