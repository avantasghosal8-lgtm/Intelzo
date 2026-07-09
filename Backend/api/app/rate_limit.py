"""Reusable per-minute rate limiting (Phase 6 §4), generalized from the
Redis-`INCR` pattern `routers/embed_tokens.py` already hand-rolled for
`POST /embed-tokens` (kept as-is there — it's keyed by embed_key, not IP,
which is the more precise key for that specific route). This version is for
routes with no pre-auth identity of their own to key on — login endpoints,
mainly — so it keys on the caller's IP instead.
"""

from __future__ import annotations

import time
from collections.abc import Callable

from fastapi import HTTPException, Request

from .redis_client import redis


def rate_limit(key_prefix: str, *, limit_per_minute: int | Callable[[], int]):
    """`limit_per_minute` can be a plain int, or a zero-arg callable (e.g.
    `lambda: settings.login_rate_limit_per_minute`) — the callable form
    reads the setting fresh on every request instead of freezing whatever
    value `settings` held at route-decoration time (module import), which
    matters both for tests that monkeypatch `settings` and for any future
    hot-reload of config."""

    async def _check(request: Request) -> None:
        limit = limit_per_minute() if callable(limit_per_minute) else limit_per_minute
        client_ip = request.client.host if request.client else "unknown"
        rate_key = f"ratelimit:{key_prefix}:{client_ip}:{int(time.time() // 60)}"
        count = await redis.incr(rate_key)
        if count == 1:
            await redis.expire(rate_key, 65)
        if count > limit:
            raise HTTPException(status_code=429, detail="rate limit exceeded, try again shortly")

    return _check
