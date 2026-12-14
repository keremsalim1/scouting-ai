"""Per-request observability: one record per HTTP request, no exceptions.

Day 21's acceptance criterion is that 100% of requests are traceable, and a
criterion phrased as a percentage has to have a denominator. That is what this
module provides: every request that reaches the ASGI app produces exactly one
`RequestRecord`, so "traceable" becomes a number two counters can disagree
about rather than a claim about configuration.

Three decisions worth keeping:

**The middleware sits outside `RequestProtection`, not inside it.** A request
refused with 401, 429 or 413 (day 19) never reaches routing, so an inner
middleware would report "100% of requests" while meaning "100% of the requests
that got past the guard" - and the rejected ones are precisely the ones an
operator is looking for. The stack order is asserted by a test, because
Starlette's ordering (last `add_middleware` wins the outermost slot) is the
kind of fact that silently flips on upgrade.

**Tokens and cost are attached by the endpoint, never inferred here.** The
middleware cannot see a model call, and guessing the provider's usage block
from a response body is exactly the sort of second definition CLAUDE.md
forbids. `/sql` and `/agent` call `RequestTrace.note_llm` with the counts the
provider returned; everything else records zero calls and no cost, which is
true and useful on its own (it says where the money is not going).

**An incoming `X-Request-ID` is validated before it is trusted or echoed.**
The header goes back out on the response, so an unchecked value is a header
injection; and an unchecked value is also a poor correlation key. Anything
that is not short printable ASCII is replaced with a generated id rather than
rejected - the caller's framing mistake should not fail their request, but it
should not pollute the log either.

The sink itself is a bounded in-process ring. It is a measuring instrument
with the lifetime of the process, not a telemetry backend: `make obs-report`
drives live traffic and reads it back. Durability belongs to the structured
log line, which goes to `logging` and therefore to wherever the deployment
sends it.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import ceil
from threading import Lock

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from football_ai.pricing import cost_usd

REQUEST_ID_HEADER = "X-Request-ID"
MAX_REQUEST_ID_LEN = 64
DEFAULT_CAPACITY = 2048

logger = logging.getLogger("football_ai.requests")


def valid_request_id(value: str | None) -> bool:
    """Short printable ASCII with no spaces: safe to echo, usable as a key."""
    if not value or len(value) > MAX_REQUEST_ID_LEN:
        return False
    return value.isascii() and value.isprintable() and " " not in value


@dataclass(frozen=True)
class LlmCall:
    model: str
    prompt_tokens: int
    completion_tokens: int

    @property
    def cost(self) -> float | None:
        return cost_usd(self.model, self.prompt_tokens, self.completion_tokens)


@dataclass(frozen=True)
class RequestRecord:
    request_id: str
    method: str
    path: str
    status: int
    duration_ms: float
    llm_calls: tuple[LlmCall, ...] = ()

    @property
    def prompt_tokens(self) -> int:
        return sum(call.prompt_tokens for call in self.llm_calls)

    @property
    def completion_tokens(self) -> int:
        return sum(call.completion_tokens for call in self.llm_calls)

    @property
    def cost_usd(self) -> float | None:
        """USD for this request, or None when any model used has no listed price.

        None rather than a partial sum: day 16 keeps one price table so that
        the same model costs the same in every report, and a total that
        quietly omitted an unpriced call would read as a complete figure.
        """
        if not self.llm_calls:
            return 0.0
        costs = [call.cost for call in self.llm_calls]
        if any(cost is None for cost in costs):
            return None
        return sum(cost for cost in costs if cost is not None)


class RequestTrace:
    """The mutable half of a record, handed to the endpoint via request state."""

    def __init__(self, request_id: str, method: str, path: str) -> None:
        self.request_id = request_id
        self.method = method
        self.path = path
        self.llm_calls: list[LlmCall] = []

    def note_llm(self, model: str, prompt_tokens: int, completion_tokens: int) -> None:
        self.llm_calls.append(LlmCall(model, int(prompt_tokens), int(completion_tokens)))

    def finish(self, *, status: int, duration_ms: float) -> RequestRecord:
        return RequestRecord(
            request_id=self.request_id,
            method=self.method,
            path=self.path,
            status=status,
            duration_ms=duration_ms,
            llm_calls=tuple(self.llm_calls),
        )


class RequestLog:
    """Thread-safe bounded sink. uvicorn serves sync endpoints from a pool."""

    def __init__(self, capacity: int = DEFAULT_CAPACITY) -> None:
        if capacity < 1:
            raise ValueError("capacity must be positive")
        self.capacity = capacity
        self._records: deque[RequestRecord] = deque(maxlen=capacity)
        self._lock = Lock()
        self._seen = 0

    def add(self, record: RequestRecord) -> None:
        with self._lock:
            self._records.append(record)
            self._seen += 1

    def records(self) -> tuple[RequestRecord, ...]:
        with self._lock:
            return tuple(self._records)

    @property
    def seen(self) -> int:
        """Requests recorded since process start, including evicted ones.

        Kept separately from `len(records())` so that a ring that wrapped
        cannot be mistaken for traffic that never arrived.
        """
        with self._lock:
            return self._seen

    def clear(self) -> None:
        with self._lock:
            self._records.clear()
            self._seen = 0


REQUEST_LOG = RequestLog()


class RequestObservability:
    """Record one line per request, whatever the inner app does with it."""

    def __init__(self, app: ASGIApp, *, log: RequestLog | None = None) -> None:
        self.app = app
        self.log = log if log is not None else REQUEST_LOG

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = incoming if valid_request_id(incoming) else uuid.uuid4().hex
        trace = RequestTrace(request_id, scope["method"], scope["path"])
        # Starlette copies scope["state"] into `request.state`; creating it
        # here keeps the dependency in `api/deps.py` free of any fallback,
        # so a missing middleware fails loudly instead of silently untraced.
        scope.setdefault("state", {})["request_trace"] = trace

        started = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = int(message["status"])
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # `finally`, so an endpoint that raises past the error handlers is
            # still one line in the log rather than a gap. The recorded status
            # stays 500, which is what the client received.
            duration_ms = (time.perf_counter() - started) * 1000
            record = trace.finish(status=status, duration_ms=duration_ms)
            self.log.add(record)
            logger.info(
                "request",
                extra={
                    "request_id": record.request_id,
                    "method": record.method,
                    "path": record.path,
                    "status": record.status,
                    "duration_ms": round(record.duration_ms, 1),
                    "prompt_tokens": record.prompt_tokens,
                    "completion_tokens": record.completion_tokens,
                },
            )


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile, or None for an empty sample.

    Nearest rank rather than interpolation: every reported number is then an
    observed latency rather than an average of two, which is what makes "p95
    was 43.7 s" checkable against a single line in the log. The sample size
    travels with it everywhere it is printed - at n=10 a p95 is the slowest
    request, and reading it as a tail estimate overstates what was measured.
    """
    if not 0 < q <= 100:
        raise ValueError("q must be in (0, 100]")
    if not values:
        return None
    ordered = sorted(values)
    index = ceil(q / 100 * len(ordered)) - 1
    return ordered[index]


@dataclass(frozen=True)
class PathStats:
    path: str
    count: int
    p50_ms: float
    p95_ms: float
    max_ms: float
    errors: int
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float | None = 0.0
    unpriced_calls: int = 0


def summarise(records: Iterable[RequestRecord]) -> list[PathStats]:
    """Group by (method, path) and report latency with its denominator."""
    groups: dict[str, list[RequestRecord]] = {}
    for record in records:
        groups.setdefault(f"{record.method} {record.path}", []).append(record)

    stats: list[PathStats] = []
    for label, group in sorted(groups.items()):
        durations = [record.duration_ms for record in group]
        costs = [record.cost_usd for record in group]
        unpriced = sum(1 for cost in costs if cost is None)
        total_cost = None if unpriced else sum(cost or 0.0 for cost in costs)
        stats.append(
            PathStats(
                path=label,
                count=len(group),
                p50_ms=percentile(durations, 50) or 0.0,
                p95_ms=percentile(durations, 95) or 0.0,
                max_ms=max(durations),
                errors=sum(1 for record in group if record.status >= 400),
                prompt_tokens=sum(record.prompt_tokens for record in group),
                completion_tokens=sum(record.completion_tokens for record in group),
                cost_usd=total_cost,
                unpriced_calls=unpriced,
            )
        )
    return stats


@dataclass(frozen=True)
class Coverage:
    """How many requests the client made against how many were recorded."""

    issued: int
    recorded: int
    correlated: int = 0

    @property
    def ratio(self) -> float | None:
        return None if self.issued == 0 else self.recorded / self.issued

    @property
    def complete(self) -> bool:
        return self.issued > 0 and self.recorded == self.issued

    def __str__(self) -> str:
        if self.issued == 0:
            return "0/0 (ölçülmedi)"
        return f"{self.recorded}/{self.issued} (%{self.ratio * 100:.1f})"  # type: ignore[operator]


def coverage(issued_ids: Sequence[str], records: Iterable[RequestRecord]) -> Coverage:
    """Compare the ids the client sent with the ids the server recorded.

    Counting requests on both sides would answer "did the log get as many
    lines as I sent"; matching ids answers "is *this* request findable",
    which is the question an operator holding a failed response actually has.
    A client-generated id is the only way to ask it, which is why the header
    is accepted inbound and not just emitted outbound.
    """
    recorded_ids = {record.request_id for record in records}
    return Coverage(
        issued=len(issued_ids),
        recorded=len(recorded_ids),
        correlated=sum(1 for request_id in issued_ids if request_id in recorded_ids),
    )


@dataclass(frozen=True)
class CostLine:
    label: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float | None
    measured_on: str = ""
    note: str = ""


def cost_table(lines: Iterable[CostLine]) -> list[CostLine]:
    return sorted(lines, key=lambda line: line.cost_usd or 0.0, reverse=True)


__all__ = [
    "REQUEST_ID_HEADER",
    "REQUEST_LOG",
    "CostLine",
    "Coverage",
    "LlmCall",
    "PathStats",
    "RequestLog",
    "RequestObservability",
    "RequestRecord",
    "RequestTrace",
    "cost_table",
    "coverage",
    "percentile",
    "summarise",
    "valid_request_id",
]
