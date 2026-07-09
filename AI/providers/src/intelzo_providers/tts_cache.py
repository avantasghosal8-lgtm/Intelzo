"""TTS caching (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
§6 task 5): "hash(text+voice+lang+model) -> object storage; greetings and
recurring phrases stop billing chars entirely." Self-hosted-object-storage
backed (boto3 against any S3-compatible endpoint_url, e.g. MinIO) — the
same `object_storage_*` concept Backend/api/app/settings.py already has for
Phase 3's recording storage, read here from environment variables since this
package has no settings module of its own (same pattern as pipeline.py's
`_WHISPER_SERVICE_URL`: infra-level config, not per-tenant `RuntimeConfig`).

Only wraps the non-streaming `synthesize()` path, never `stream()` — a
provider that supports true streaming synthesis (declared via
`TTSCapabilities(streaming=True)`) keeps exactly its existing low-latency
behavior unchanged, since livekit-agents picks `.stream()` vs `.synthesize()`
based on that capability flag regardless of this wrapper. Caching only ever
helps the fixed, repeated-across-calls strings (greetings, canned prompts)
that already go through `.synthesize()` as a single string — which is
exactly the doc's stated target ("greetings and recurring phrases"), not
live token-by-token conversational replies.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import uuid
from typing import Any

from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions
from livekit.agents import tts as tts_base


class TTSCacheStore:
    """Thin async wrapper over a sync boto3 S3 client (run via
    asyncio.to_thread — boto3 has no native asyncio support)."""

    def __init__(self, *, endpoint_url: str, bucket: str, region: str, access_key: str, secret_key: str) -> None:
        import boto3
        from botocore.client import Config as BotoConfig

        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url or None,
            region_name=region,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            config=BotoConfig(signature_version="s3v4"),
        )

    def _get_sync(self, key: str) -> bytes | None:
        from botocore.exceptions import ClientError

        try:
            resp = self._client.get_object(Bucket=self._bucket, Key=key)
            return resp["Body"].read()
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                return None
            raise

    def _put_sync(self, key: str, data: bytes) -> None:
        self._client.put_object(Bucket=self._bucket, Key=key, Body=data, ContentType="audio/pcm")

    async def get(self, key: str) -> bytes | None:
        return await asyncio.to_thread(self._get_sync, key)

    async def put(self, key: str, data: bytes) -> None:
        await asyncio.to_thread(self._put_sync, key, data)


def cache_key_for(prefix: str, text: str) -> str:
    digest = hashlib.sha256(f"{prefix}|{text}".encode("utf-8")).hexdigest()
    return f"tts-cache/{digest}.pcm"


class CachingTTS(tts_base.TTS):
    """Wraps any livekit-agents TTS instance. `cache_key_prefix` should
    capture everything besides the text itself that affects the resulting
    audio (provider, model, voice/speaker params, language) — pipeline.py
    builds this from the tenant's `RuntimeConfig.tts`/`.language`."""

    def __init__(self, wrapped: tts_base.TTS, *, cache_key_prefix: str, store: TTSCacheStore) -> None:
        super().__init__(
            capabilities=wrapped.capabilities, sample_rate=wrapped.sample_rate, num_channels=wrapped.num_channels
        )
        self._wrapped = wrapped
        self._cache_key_prefix = cache_key_prefix
        self._store = store

    @property
    def model(self) -> str:
        return self._wrapped.model

    @property
    def provider(self) -> str:
        return self._wrapped.provider

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts_base.ChunkedStream:
        return _CachingChunkedStream(tts=self, input_text=text, conn_options=conn_options)

    def stream(self, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS) -> tts_base.SynthesizeStream:
        # Deliberately uncached passthrough — see module docstring.
        return self._wrapped.stream(conn_options=conn_options)

    def prewarm(self) -> None:
        self._wrapped.prewarm()

    async def aclose(self) -> None:
        await self._wrapped.aclose()


class _CachingChunkedStream(tts_base.ChunkedStream):
    def __init__(self, *, tts: CachingTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._tts: CachingTTS = tts

    async def _run(self, output_emitter: tts_base.AudioEmitter) -> None:
        key = cache_key_for(self._tts._cache_key_prefix, self.input_text)
        cached = await self._tts._store.get(key)

        output_emitter.initialize(
            request_id=str(uuid.uuid4()),
            sample_rate=self._tts.sample_rate,
            num_channels=self._tts.num_channels,
            mime_type="audio/pcm",
        )

        if cached is not None:
            output_emitter.push(cached)
            output_emitter.flush()
            return

        buffer = bytearray()
        async with self._tts._wrapped.synthesize(self.input_text, conn_options=self._conn_options) as stream:
            async for event in stream:
                data = event.frame.data.tobytes()
                buffer.extend(data)
                output_emitter.push(data)
        output_emitter.flush()

        if buffer:
            # Fire-and-forget: a cache-write failure must never surface as a
            # live-call error — the audio has already been pushed above.
            asyncio.create_task(self._safe_cache_write(key, bytes(buffer)))

    async def _safe_cache_write(self, key: str, data: bytes) -> None:
        try:
            await self._tts._store.put(key, data)
        except Exception:
            from livekit.agents.log import logger

            logger.exception("TTS cache write failed for key %s", key)


_store_singleton: TTSCacheStore | None = None
_store_configured = False


def _tts_cache_store() -> TTSCacheStore | None:
    """Blank endpoint/bucket = "not configured" (same gating philosophy as
    every `object_storage_*`-gated feature in Backend/api) — silently skip
    caching rather than erroring, since this is a cost optimization, not a
    correctness requirement."""
    global _store_singleton, _store_configured
    if _store_configured:
        return _store_singleton

    endpoint_url = os.environ.get("OBJECT_STORAGE_ENDPOINT_URL", "")
    bucket = os.environ.get("OBJECT_STORAGE_BUCKET", "")
    _store_configured = True
    if not bucket:
        return None
    _store_singleton = TTSCacheStore(
        endpoint_url=endpoint_url,
        bucket=bucket,
        region=os.environ.get("OBJECT_STORAGE_REGION", "ap-south-1"),
        access_key=os.environ.get("OBJECT_STORAGE_ACCESS_KEY", ""),
        secret_key=os.environ.get("OBJECT_STORAGE_SECRET_KEY", ""),
    )
    return _store_singleton


def maybe_wrap_with_cache(tts: tts_base.TTS, *, provider: str, language: str, params: dict[str, Any]) -> tts_base.TTS:
    store = _tts_cache_store()
    if store is None:
        return tts
    prefix = f"{provider}:{language}:{json.dumps(params, sort_keys=True)}"
    return CachingTTS(tts, cache_key_prefix=prefix, store=store)
