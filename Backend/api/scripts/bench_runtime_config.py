"""Runtime-config latency benchmark (phase-2 doc §7: "p95 < 50ms cached /
< 150ms uncached"). The Redis-cache code path itself is covered by
correctness tests (tests/test_runtime_config.py) but latency was never
actually measured — this does that, against a real running Backend/api and
the seeded demo tenant.

Usage (Backend/api must be running, demo tenant seeded):
    uv run python scripts/bench_runtime_config.py
"""

from __future__ import annotations

import asyncio
import statistics
import time

import httpx

from app.redis_client import redis

_BASE_URL = "http://127.0.0.1:8000"
_ENTRY_POINT = "web_default"
_ITERATIONS = 200


async def _time_request(client: httpx.AsyncClient) -> float:
    start = time.perf_counter()
    resp = await client.get("/runtime-config", params={"entry_point": _ENTRY_POINT})
    resp.raise_for_status()
    return (time.perf_counter() - start) * 1000


def _percentile(samples: list[float], pct: float) -> float:
    return statistics.quantiles(samples, n=100)[int(pct) - 1]


async def main() -> None:
    async with httpx.AsyncClient(base_url=_BASE_URL, timeout=10.0) as client:
        # Warm the cache once, then measure N cache-hit requests.
        await client.get("/runtime-config", params={"entry_point": _ENTRY_POINT})
        cached = [await _time_request(client) for _ in range(_ITERATIONS)]

        # Force a genuine cache miss each iteration by deleting the Redis key
        # right before the request — same cache_key format runtime_config.py
        # itself uses (`rc:{entry_point}`).
        uncached = []
        for _ in range(_ITERATIONS):
            await redis.delete(f"rc:{_ENTRY_POINT}")
            uncached.append(await _time_request(client))

    print(f"cached   (n={_ITERATIONS}): p50={_percentile(cached, 50):.1f}ms  p95={_percentile(cached, 95):.1f}ms  max={max(cached):.1f}ms")
    print(f"uncached (n={_ITERATIONS}): p50={_percentile(uncached, 50):.1f}ms  p95={_percentile(uncached, 95):.1f}ms  max={max(uncached):.1f}ms")
    print()
    print(f"budget: cached p95 < 50ms  ->  {'PASS' if _percentile(cached, 95) < 50 else 'FAIL'}")
    print(f"budget: uncached p95 < 150ms  ->  {'PASS' if _percentile(uncached, 95) < 150 else 'FAIL'}")


if __name__ == "__main__":
    asyncio.run(main())
