from __future__ import annotations

from redis.asyncio import Redis

from .settings import settings

redis = Redis.from_url(settings.redis_url, decode_responses=True)
