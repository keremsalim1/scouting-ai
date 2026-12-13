"""Verify request protection before database or provider work begins."""

import asyncio
from collections.abc import Iterator
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from football_ai.api import deps, security
from football_ai.api.app import create_app
from football_ai.api.security import API_KEY_HEADER, RequestProtection, SecuritySettings

KEY = "test-api-key"
AUTH = {API_KEY_HEADER: KEY}


@pytest.fixture
def client() -> Iterator[TestClient]:
    app = create_app(security=SecuritySettings(KEY, requests_per_minute=2, max_body_bytes=64))

    def unexpected_db_call() -> None:
        pytest.fail("Rejected requests must not open a database connection")

    app.dependency_overrides[deps.readonly_conn] = unexpected_db_call
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("headers", [{}, {API_KEY_HEADER: "wrong"}])
def test_protected_routes_reject_missing_or_invalid_keys(
    client: TestClient, headers: dict[str, str]
) -> None:
    assert client.get("/players?q=Rodri", headers=headers).status_code == 401
    assert client.post("/sql", headers=headers, content=b"{" * 65).status_code == 401


def test_an_unconfigured_key_keeps_routes_closed() -> None:
    with TestClient(create_app(security=SecuritySettings())) as client:
        assert client.get("/players?q=Rodri", headers=AUTH).status_code == 401


def test_swagger_lists_the_required_header(client: TestClient) -> None:
    docs = client.get("/openapi.json").json()
    assert docs["components"]["securitySchemes"]["APIKeyHeader"]["name"] == API_KEY_HEADER
    assert docs["paths"]["/sql"]["post"]["security"] == [{"APIKeyHeader": []}]
    assert "security" not in docs["paths"]["/health"]["get"]


def test_quota_is_shared_and_expires_without_using_wall_time(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = Mock(return_value=10.0)
    monkeypatch.setattr(security, "monotonic", clock)
    invalid_json = {"content": b"{", "headers": {**AUTH, "Content-Type": "application/json"}}

    assert client.post("/sql").status_code == 401
    assert client.post("/sql", **invalid_json).status_code == 422
    clock.return_value = 15.0
    assert client.post("/agent", **invalid_json).status_code == 422
    clock.return_value = 25.0
    limited = client.post("/sql", **invalid_json)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "45"
    assert client.get("/openapi.json").status_code == 200
    clock.return_value = 70.0
    assert client.post("/sql", **invalid_json).status_code == 422


def test_declared_body_size_gets_413_before_json_validation(client: TestClient) -> None:
    assert client.post("/sql", headers=AUTH, content=b"{" * 65).status_code == 413
    headers = {**AUTH, "Content-Type": "application/json"}
    assert client.post("/sql", headers=headers, content=b"{" * 64).status_code == 422


@pytest.mark.parametrize("declared_size", [None, b"4"])
def test_streamed_body_limit_counts_bytes_before_dispatch(declared_size: bytes | None) -> None:
    headers = [(b"x-api-key", KEY.encode())]
    if declared_size is not None:
        headers.append((b"content-length", declared_size))
    scope = {"type": "http", "path": "/sql", "method": "POST", "headers": headers}
    downstream = AsyncMock()
    protected = RequestProtection(downstream, settings=SecuritySettings(KEY, max_body_bytes=4))
    receive = AsyncMock(
        side_effect=[
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"cde", "more_body": True},
        ]
    )
    send = AsyncMock()
    asyncio.run(protected(scope, receive, send))
    assert send.await_args_list[0].args[0]["status"] == 413
    assert receive.await_count == 2
    downstream.assert_not_awaited()


def test_streamed_body_at_the_limit_is_replayed() -> None:
    scope = {
        "type": "http",
        "path": "/agent",
        "method": "POST",
        "headers": [(b"x-api-key", KEY.encode())],
    }

    async def downstream(scope, receive, send) -> None:
        assert await receive() == {"type": "http.request", "body": b"abcd", "more_body": False}
        assert await receive() == {"type": "http.disconnect"}

    protected = RequestProtection(downstream, settings=SecuritySettings(KEY, max_body_bytes=4))
    receive = AsyncMock(
        side_effect=[
            {"type": "http.request", "body": b"ab", "more_body": True},
            {"type": "http.request", "body": b"cd", "more_body": False},
            {"type": "http.disconnect"},
        ]
    )
    asyncio.run(protected(scope, receive, AsyncMock()))
    assert receive.await_count == 3
