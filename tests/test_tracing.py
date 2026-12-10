"""Langfuse tracing: three states, and the third one is the point."""

from __future__ import annotations

import pytest

from football_ai.tracing import REQUIRED_KEYS, configured, enable


def test_without_keys_tracing_is_off_and_nothing_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key in (*REQUIRED_KEYS, "LANGFUSE_HOST"):
        monkeypatch.delenv(key, raising=False)
    assert configured() is False
    status = enable()
    assert status.state == "off"
    assert status.enabled is False
    assert "LANGFUSE_PUBLIC_KEY" in status.detail


def test_half_configured_is_off_and_names_the_missing_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    status = enable()
    assert status.state == "off"
    assert "LANGFUSE_SECRET_KEY" in status.detail


def test_keys_without_the_package_is_reported_not_swallowed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The state that needs fixing. A boolean could not tell it from "off",
    # and a run that silently traced nothing gets its missing data blamed on
    # the agent.
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk")
    monkeypatch.setitem(__import__("sys").modules, "langfuse", None)
    status = enable()
    assert status.state == "unavailable"
    assert "langfuse" in status.detail
    assert status.enabled is False
