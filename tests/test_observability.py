"""Request observability: the coverage number, and what can make it lie.

The acceptance criterion for day 21 is a ratio, so these tests are mostly
about the denominator. Two of them exist specifically because a measurement
that can only report 100% is indistinguishable from one that never ran
(D-042): `test_nothing_is_recorded_without_the_middleware` and
`test_a_request_refused_by_the_guard_is_still_recorded` break the instrument
in the two ways it can plausibly break and assert that the number moves.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from starlette.responses import PlainTextResponse

from football_ai.api import deps
from football_ai.api.app import create_app
from football_ai.api.security import API_KEY_HEADER, SecuritySettings
from football_ai.observability import (
    REQUEST_ID_HEADER,
    Coverage,
    LlmCall,
    RequestLog,
    RequestObservability,
    RequestRecord,
    RequestTrace,
    coverage,
    percentile,
    summarise,
    valid_request_id,
)


def _record(
    path: str = "/x",
    *,
    status: int = 200,
    duration_ms: float = 1.0,
    calls: tuple[LlmCall, ...] = (),
    request_id: str = "abc",
    method: str = "GET",
) -> RequestRecord:
    return RequestRecord(
        request_id=request_id,
        method=method,
        path=path,
        status=status,
        duration_ms=duration_ms,
        llm_calls=calls,
    )


class TestPercentile:
    def test_nearest_rank_returns_an_observed_value(self) -> None:
        values = [10.0, 20.0, 30.0, 40.0]
        # Not 37.5: an interpolated p95 is a number nobody measured, and the
        # report quotes these next to a request id.
        assert percentile(values, 95) == 40.0
        assert percentile(values, 50) == 20.0

    def test_single_sample_is_every_percentile(self) -> None:
        assert percentile([7.0], 50) == 7.0
        assert percentile([7.0], 95) == 7.0

    def test_empty_sample_has_no_percentile(self) -> None:
        assert percentile([], 95) is None

    @pytest.mark.parametrize("q", [0, -1, 101])
    def test_rejects_a_quantile_outside_the_range(self, q: float) -> None:
        with pytest.raises(ValueError):
            percentile([1.0], q)


class TestRequestId:
    @pytest.mark.parametrize(
        "value",
        ["abc", "a" * 64, "req-1_2.3"],
    )
    def test_accepts_short_printable_ascii(self, value: str) -> None:
        assert valid_request_id(value) is True

    @pytest.mark.parametrize(
        "value",
        [
            None,
            "",
            "a" * 65,
            "has space",
            "crlf\r\nX-Injected: 1",
            "tab\there",
            "ünicode",
        ],
    )
    def test_rejects_anything_that_cannot_be_echoed_safely(self, value: str | None) -> None:
        assert valid_request_id(value) is False


class TestRequestLog:
    def test_seen_counts_evicted_records_separately_from_the_ring(self) -> None:
        log = RequestLog(capacity=2)
        for index in range(5):
            log.add(_record(request_id=str(index)))
        assert log.seen == 5
        assert len(log.records()) == 2
        assert [record.request_id for record in log.records()] == ["3", "4"]

    def test_capacity_must_be_positive(self) -> None:
        with pytest.raises(ValueError):
            RequestLog(capacity=0)


class TestCost:
    def test_a_request_with_no_model_call_costs_zero_not_unknown(self) -> None:
        assert _record().cost_usd == 0.0

    def test_an_unpriced_model_makes_the_total_unknown_rather_than_partial(self) -> None:
        record = _record(
            calls=(
                LlmCall("gemini/gemini-3.1-flash-lite", 1000, 1000),
                LlmCall("some/unlisted-model", 1000, 1000),
            )
        )
        assert record.cost_usd is None
        assert record.prompt_tokens == 2000

    def test_summarise_reports_the_denominator_with_the_percentile(self) -> None:
        records = [
            _record("/a", duration_ms=10.0),
            _record("/a", duration_ms=30.0),
            _record("/a", duration_ms=20.0, status=500),
            _record("/b", duration_ms=5.0),
        ]
        stats = {line.path: line for line in summarise(records)}
        assert stats["GET /a"].count == 3
        assert stats["GET /a"].p50_ms == 20.0
        assert stats["GET /a"].p95_ms == 30.0
        assert stats["GET /a"].errors == 1
        assert stats["GET /b"].count == 1


class TestCoverage:
    def test_correlates_by_the_ids_the_client_sent(self) -> None:
        issued = ["one", "two", "three"]
        records = [_record(request_id="one"), _record(request_id="three")]
        result = coverage(issued, records)
        assert result.correlated == 2
        assert result.complete is False

    def test_nothing_issued_is_not_full_coverage(self) -> None:
        empty = Coverage(issued=0, recorded=0)
        assert empty.ratio is None
        assert empty.complete is False


def _probe_app(log: RequestLog) -> FastAPI:
    app = FastAPI()

    @app.get("/ok")
    def ok() -> PlainTextResponse:
        return PlainTextResponse("ok")

    @app.get("/boom")
    def boom() -> PlainTextResponse:
        raise RuntimeError("deliberate")

    @app.get("/refused")
    def refused() -> PlainTextResponse:
        raise HTTPException(status_code=422, detail="no")

    app.add_middleware(RequestObservability, log=log)
    return app


class TestMiddleware:
    def test_one_record_per_request_whatever_the_status(self) -> None:
        log = RequestLog()
        client = TestClient(_probe_app(log), raise_server_exceptions=False)
        client.get("/ok")
        client.get("/refused")
        client.get("/missing")
        assert log.seen == 3
        assert [record.status for record in log.records()] == [200, 422, 404]

    def test_an_endpoint_that_raises_is_a_line_not_a_gap(self) -> None:
        log = RequestLog()
        client = TestClient(_probe_app(log), raise_server_exceptions=False)
        client.get("/boom")
        assert log.seen == 1
        assert log.records()[0].status == 500

    def test_the_response_carries_the_id_back(self) -> None:
        log = RequestLog()
        client = TestClient(_probe_app(log))
        response = client.get("/ok")
        assert response.headers[REQUEST_ID_HEADER] == log.records()[0].request_id

    def test_a_client_id_is_reused_so_the_caller_can_find_its_own_request(self) -> None:
        log = RequestLog()
        client = TestClient(_probe_app(log))
        response = client.get("/ok", headers={REQUEST_ID_HEADER: "caller-42"})
        assert response.headers[REQUEST_ID_HEADER] == "caller-42"
        assert log.records()[0].request_id == "caller-42"

    def test_an_unusable_client_id_is_replaced_rather_than_echoed(self) -> None:
        log = RequestLog()
        client = TestClient(_probe_app(log))
        response = client.get("/ok", headers={REQUEST_ID_HEADER: "a" * 200})
        assert response.headers[REQUEST_ID_HEADER] != "a" * 200
        assert len(log.records()[0].request_id) == 32

    def test_tokens_noted_by_the_endpoint_reach_the_record(self) -> None:
        log = RequestLog()
        app = FastAPI()

        @app.get("/llm")
        def llm(trace: deps.Trace) -> PlainTextResponse:
            trace.note_llm("gemini/gemini-3.1-flash-lite", 1000, 500)
            return PlainTextResponse("ok")

        app.add_middleware(RequestObservability, log=log)
        TestClient(app).get("/llm")
        record = log.records()[0]
        assert (record.prompt_tokens, record.completion_tokens) == (1000, 500)
        assert record.cost_usd is not None and record.cost_usd > 0

    def test_the_dependency_refuses_to_invent_a_trace(self) -> None:
        """No middleware, no silent fallback object.

        A fallback would let an endpoint report its tokens into nothing while
        the coverage report, reading the same empty log, still said 100%.
        """
        app = FastAPI()

        @app.get("/llm")
        def llm(trace: deps.Trace) -> PlainTextResponse:  # pragma: no cover - raises
            return PlainTextResponse("ok")

        client = TestClient(app, raise_server_exceptions=False)
        assert client.get("/llm").status_code == 500


@pytest.fixture
def key() -> str:
    return "test-api-key"


@pytest.fixture
def observed_client(key: str) -> Iterator[tuple[TestClient, RequestLog]]:
    log = RequestLog()
    app = create_app(security=SecuritySettings(api_key=key), request_log=log)
    with TestClient(app) as client:
        yield client, log


class TestApiCoverage:
    def test_a_request_refused_by_the_guard_is_still_recorded(
        self, observed_client: tuple[TestClient, RequestLog], key: str
    ) -> None:
        """The 401 path is the one an inner middleware would miss.

        Day 19's `RequestProtection` answers before routing, so this asserts
        the stack order rather than the comment about it.
        """
        client, log = observed_client
        unauthorised = client.get("/players", params={"q": "ro", "season": "2025/26"})
        assert unauthorised.status_code == 401
        assert log.seen == 1
        assert log.records()[0].status == 401
        assert REQUEST_ID_HEADER in unauthorised.headers

    def test_an_oversized_body_is_recorded_too(self, key: str) -> None:
        log = RequestLog()
        app = create_app(
            security=SecuritySettings(api_key=key, max_body_bytes=32),
            request_log=log,
        )
        with TestClient(app) as client:
            response = client.post(
                "/sql",
                json={"question": "x" * 500},
                headers={API_KEY_HEADER: key},
            )
        assert response.status_code == 413
        assert [record.status for record in log.records()] == [413]

    def test_nothing_is_recorded_without_the_middleware(self, key: str) -> None:
        """The negative control: prove the instrument can report less than 100%."""
        log = RequestLog()
        app = create_app(
            security=SecuritySettings(api_key=key),
            request_log=log,
            observe=False,
        )
        with TestClient(app) as client:
            response = client.get("/players", params={"q": "ro", "season": "2025/26"})
        assert response.status_code == 401
        assert log.seen == 0
        assert REQUEST_ID_HEADER not in response.headers

    def test_the_operator_view_needs_the_key(
        self, observed_client: tuple[TestClient, RequestLog], key: str
    ) -> None:
        client, _ = observed_client
        assert client.get("/ops/requests").status_code == 401
        allowed = client.get("/ops/requests", headers={API_KEY_HEADER: key})
        assert allowed.status_code == 200
        body = allowed.json()
        # Its own request is in there: the view is served after the record is
        # opened and before it is closed, so `seen` lags by exactly this one.
        assert body["returned"] == body["seen"]
        assert body["tracing"] in {"off", "on", "unavailable"}

    def test_the_operator_view_is_capped(
        self, observed_client: tuple[TestClient, RequestLog], key: str
    ) -> None:
        client, _ = observed_client
        assert (
            client.get("/ops/requests", params={"limit": 99999}, headers={API_KEY_HEADER: key})
        ).status_code == 422


class TestTraceObject:
    def test_finish_freezes_what_the_endpoint_noted(self) -> None:
        trace = RequestTrace("id", "POST", "/sql")
        trace.note_llm("m", 1, 2)
        record = trace.finish(status=200, duration_ms=5.0)
        trace.note_llm("m", 100, 200)
        assert record.prompt_tokens == 1
        assert record.completion_tokens == 2
