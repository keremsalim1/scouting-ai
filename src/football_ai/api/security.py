"""HTTP request limits, enforced before FastAPI reads a body or runs dependencies."""

from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass, field
from hmac import compare_digest
from math import ceil
from threading import Lock
from time import monotonic

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from football_ai.data.db import load_env

API_KEY_ENV = "SCOUTING_API_KEY"
API_KEY_HEADER = "X-API-Key"
PUBLIC_READ_PATHS = frozenset(
    {"/health", "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
)


@dataclass(frozen=True)
class SecuritySettings:
    api_key: str = field(default="", repr=False)
    requests_per_minute: int = 60
    max_body_bytes: int = 16 * 1024

    def __post_init__(self) -> None:
        if self.api_key and (
            not self.api_key.isascii() or not self.api_key.isprintable() or " " in self.api_key
        ):
            raise ValueError(f"{API_KEY_ENV} must contain printable ASCII without spaces")
        if self.requests_per_minute < 1 or self.max_body_bytes < 1:
            raise ValueError("API_REQUESTS_PER_MINUTE and API_MAX_BODY_BYTES must be positive")

    @classmethod
    def from_env(cls) -> SecuritySettings:
        load_env()
        return cls(
            api_key=os.environ.get(API_KEY_ENV, ""),
            requests_per_minute=int(os.environ.get("API_REQUESTS_PER_MINUTE", "60")),
            max_body_bytes=int(os.environ.get("API_MAX_BODY_BYTES", str(16 * 1024))),
        )


class RequestProtection:
    def __init__(self, app: ASGIApp, *, settings: SecuritySettings | None = None) -> None:
        self.app = app
        self.settings = settings if settings is not None else SecuritySettings.from_env()
        self._key = self.settings.api_key.encode("ascii")
        self._requests: deque[float] = deque()
        self._lock = Lock()

    def _retry_after(self) -> int | None:
        # A single shared key has a single rolling quota, with bounded storage.
        with self._lock:
            now = monotonic()
            while self._requests and self._requests[0] <= now - 60:
                self._requests.popleft()
            if len(self._requests) >= self.settings.requests_per_minute:
                return ceil(self._requests[0] + 60 - now)
            self._requests.append(now)
            return None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        # Starlette includes root_path in scope["path"] when mounted under a prefix.
        path = scope["path"]
        root = scope.get("root_path", "").rstrip("/")
        if path.startswith(f"{root}/"):
            path = path[len(root) :]
        if scope["method"] not in {"GET", "HEAD"} or path not in PUBLIC_READ_PATHS:
            keys = headers.getlist(API_KEY_HEADER)
            if (
                not self._key
                or len(keys) != 1
                or not compare_digest(keys[0].encode("latin-1"), self._key)
            ):
                response = JSONResponse(
                    {"detail": "A valid API key is required."},
                    status_code=401,
                    headers={"WWW-Authenticate": "APIKey"},
                )
                await response(scope, receive, send)
                return

            retry_after = self._retry_after()
            if retry_after is not None:
                response = JSONResponse(
                    {"detail": "API request rate exceeded."},
                    status_code=429,
                    headers={"Retry-After": str(retry_after)},
                )
                await response(scope, receive, send)
                return

        limit = self.settings.max_body_bytes
        declared = headers.get("content-length")
        too_large = JSONResponse({"detail": "Request body is too large."}, status_code=413)
        if declared is not None:
            if not declared.isascii() or not declared.isdecimal():
                response = JSONResponse({"detail": "Invalid Content-Length."}, status_code=400)
                await response(scope, receive, send)
                return
            length = declared.lstrip("0")
            if len(length) > len(str(limit)) or int(length or "0") > limit:
                await too_large(scope, receive, send)
                return

        # Count actual bytes even when no length was declared. Delay routing
        # until the complete body has passed so rejected requests do no work.
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await too_large(scope, receive, send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        pending = True

        async def replay() -> Message:
            nonlocal pending
            if pending:
                pending = False
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, replay, send)
