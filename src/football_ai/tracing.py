"""Optional Langfuse tracing for LiteLLM calls.

Off unless the environment says otherwise, and that is the decision rather
than an oversight. Day 21 owns the dashboards; what day 16 needs is for a
benchmark run to be *traceable* when there is somewhere to send it, and to
stay runnable when there is not.

Three states, and the report prints which one it was in:

* `off`       - no keys in the environment. Nothing is sent, nothing fails.
* `on`        - keys present and the `langfuse` package imported; LiteLLM
                sends a trace per model call.
* `unavailable` - keys present but the package is missing. Reported rather
                than swallowed: a run that silently traced nothing while the
                operator believed it was tracing is a run whose absence of
                data gets blamed on the agent.

Why a status string rather than a boolean: a boolean cannot tell the third
state from the first, and the third is the one that needs fixing. The same
posture as day 5's dropped parameters - a degradation that is recorded is
comparable, a silent one is not.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

# Langfuse's own variable names, so an existing setup needs no translation.
REQUIRED_KEYS = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY")


@dataclass(frozen=True)
class TracingStatus:
    state: str
    detail: str = ""

    def __str__(self) -> str:
        return f"{self.state}" + (f" ({self.detail})" if self.detail else "")

    @property
    def enabled(self) -> bool:
        return self.state == "on"


def configured() -> bool:
    return all(os.environ.get(key) for key in REQUIRED_KEYS)


def enable(*, tags: list[str] | None = None) -> TracingStatus:
    """Attach Langfuse to LiteLLM if it is both configured and installed."""
    missing = [key for key in REQUIRED_KEYS if not os.environ.get(key)]
    if missing:
        return TracingStatus("off", f"{', '.join(missing)} tanımlı değil")

    try:
        import langfuse  # noqa: F401
    except ImportError:
        # Not an error that should end a $0.66 benchmark run.
        return TracingStatus("unavailable", "langfuse paketi kurulu değil: `uv add langfuse`")

    import litellm

    callbacks = list(litellm.success_callback or [])
    if "langfuse" not in callbacks:
        callbacks.append("langfuse")
    litellm.success_callback = callbacks

    failure = list(litellm.failure_callback or [])
    if "langfuse" not in failure:
        failure.append("langfuse")
    litellm.failure_callback = failure

    if tags:
        litellm.langfuse_default_tags = tags

    host = os.environ.get("LANGFUSE_HOST", "https://cloud.langfuse.com")
    return TracingStatus("on", host)
