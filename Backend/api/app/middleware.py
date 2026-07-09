"""Request-scoped logging context + baseline security headers + HTTP
latency metrics (Phase 6 §3/§4).

Plain ASGI middleware, not Starlette's BaseHTTPMiddleware — that class runs
the downstream app in a separate anyio task in recent Starlette versions,
which breaks contextvar propagation from middleware into route handlers.
A raw ASGI middleware calls `self.app(...)` directly in the same coroutine,
so contextvars set here are visible all the way down to the handler and any
logger call it makes, which is the entire point (see app/logging_config.py).
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Awaitable, Callable

from starlette.datastructures import MutableHeaders
from starlette.types import Message, Receive, Scope, Send

from .logging_config import call_id_var, request_id_var, tenant_id_var
from .metrics import http_request_duration_seconds

_SECURITY_HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"strict-origin-when-cross-origin"),
    # Harmless to send before TLS exists (browsers only honor it over https)
    # and one less thing to remember to add once a real domain/cert does.
    (b"strict-transport-security", b"max-age=63072000; includeSubDomains"),
]


def _header(scope: Scope, name: bytes) -> str | None:
    for key, value in scope.get("headers", []):
        if key == name:
            return value.decode()
    return None


class RequestContextMiddleware:
    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = _header(scope, b"x-request-id") or uuid.uuid4().hex
        rid_token = request_id_var.set(request_id)
        tid_token = tenant_id_var.set(None)
        cid_token = call_id_var.set(None)

        status_code = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(scope=message)
                headers.append("x-request-id", request_id)
                for name, value in _SECURITY_HEADERS:
                    headers.append(name.decode(), value.decode())
            await send(message)

        start = time.perf_counter()
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            # scope["route"] is only populated by Starlette's router *after*
            # matching, i.e. by the time self.app(...) above returns — using
            # the route's path template (e.g. "/calls/{call_id}") instead of
            # the raw resolved path keeps this a bounded label set instead of
            # one series per UUID that has ever been requested.
            route = scope.get("route")
            path_label = getattr(route, "path", None) or scope.get("path", "unknown")
            http_request_duration_seconds.labels(
                method=scope.get("method", "GET"), path=path_label, status=str(status_code)
            ).observe(time.perf_counter() - start)
            request_id_var.reset(rid_token)
            tenant_id_var.reset(tid_token)
            call_id_var.reset(cid_token)
