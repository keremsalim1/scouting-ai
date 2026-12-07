"""config/agent.yaml is validated on load, because every bad value is silent.

A `max_steps` of 0 answers every question with "step limit reached"; a
`methodology_mode` typo falls back to a mode whose abstention day 10 measured
as untrustworthy; a tiny `max_tool_chars` truncates every profile into
something that still reads complete.
"""

from __future__ import annotations

import pytest

from football_ai.agents import config as agent_config

VALID = {
    "version": 1,
    "max_steps": 6,
    "max_calls_per_step": 4,
    "similar_default_n": 10,
    "similar_weighting": "role",
    "methodology_mode": "hybrid_rerank",
    "max_sql_rows": 20,
    "max_tool_chars": 12000,
}


def test_the_shipped_file_loads_and_matches_the_plan() -> None:
    cfg = agent_config.load()
    # The plan's budget for day 13 is six tool rounds.
    assert cfg.max_steps == 6
    assert cfg.methodology_mode == "hybrid_rerank"
    assert cfg.similar_weighting == "role"


def test_parse_accepts_the_valid_document() -> None:
    cfg = agent_config.parse(dict(VALID))
    assert cfg.max_calls_per_step == 4
    assert cfg.max_sql_rows == 20


@pytest.mark.parametrize("field", sorted(VALID))
def test_every_field_is_required(field: str) -> None:
    raw = {key: value for key, value in VALID.items() if key != field}
    with pytest.raises(ValueError, match=f"missing required field '{field}'"):
        agent_config.parse(raw)


@pytest.mark.parametrize("value", [0, -1, 1.5, True, "6"])
def test_max_steps_must_be_a_positive_integer(value: object) -> None:
    with pytest.raises(ValueError, match="max_steps must be a positive integer"):
        agent_config.parse({**VALID, "max_steps": value})


def test_unknown_weighting_is_refused() -> None:
    with pytest.raises(ValueError, match="similar_weighting"):
        agent_config.parse({**VALID, "similar_weighting": "cosine"})


def test_unknown_retrieval_mode_is_refused() -> None:
    # Not a typo check: `dense` is a real mode whose abstention is only
    # approximate (D-035), so the value is pinned in config rather than
    # exposed to the model, and a wrong one here must not load.
    with pytest.raises(ValueError, match="methodology_mode"):
        agent_config.parse({**VALID, "methodology_mode": "hybrid-rerank"})


def test_a_tool_budget_too_small_for_one_profile_is_refused() -> None:
    with pytest.raises(ValueError, match="max_tool_chars"):
        agent_config.parse({**VALID, "max_tool_chars": 500})
