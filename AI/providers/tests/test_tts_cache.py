"""Unit tests for CachingTTS (Phase 5, document/Phases/phase-5-usage-billing-and-costs.md
§6 task 5). Fully offline: a fake in-memory store (duck-typed to
TTSCacheStore's async get/put interface) and a fake underlying TTS that
counts how many times it's actually invoked — no real S3/boto3, no real
Sarvam/Piper calls.
"""

from __future__ import annotations

import asyncio

import pytest
from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions
from livekit.agents import tts as tts_base

from intelzo_providers import tts_cache as tts_cache_module
from intelzo_providers.tts_cache import CachingTTS, cache_key_for, maybe_wrap_with_cache

_SAMPLE_RATE = 8000
_NUM_CHANNELS = 1


class _FakeChunkedStream(tts_base.ChunkedStream):
    async def _run(self, output_emitter: tts_base.AudioEmitter) -> None:
        output_emitter.initialize(
            request_id="fake", sample_rate=_SAMPLE_RATE, num_channels=_NUM_CHANNELS, mime_type="audio/pcm"
        )
        data = (self.input_text.encode("utf-8") * 8)[:64].ljust(64, b"\0")
        output_emitter.push(data)
        output_emitter.flush()


class _FakeTTS(tts_base.TTS):
    def __init__(self) -> None:
        super().__init__(
            capabilities=tts_base.TTSCapabilities(streaming=False),
            sample_rate=_SAMPLE_RATE,
            num_channels=_NUM_CHANNELS,
        )
        self.call_count = 0

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts_base.ChunkedStream:
        self.call_count += 1
        return _FakeChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class _FakeStore:
    def __init__(self) -> None:
        self.data: dict[str, bytes] = {}
        self.puts = 0
        self.gets = 0

    async def get(self, key: str) -> bytes | None:
        self.gets += 1
        return self.data.get(key)

    async def put(self, key: str, data: bytes) -> None:
        self.puts += 1
        self.data[key] = data


async def _collect_bytes(tts: tts_base.TTS, text: str) -> bytes:
    async with tts.synthesize(text) as stream:
        frame = await stream.collect()
    return frame.data.tobytes()


def test_cache_key_is_stable_and_text_sensitive():
    a = cache_key_for("sarvam:hi-IN:{}", "hello")
    b = cache_key_for("sarvam:hi-IN:{}", "hello")
    c = cache_key_for("sarvam:hi-IN:{}", "goodbye")
    assert a == b
    assert a != c


@pytest.mark.asyncio
async def test_first_call_misses_cache_and_populates_it():
    wrapped = _FakeTTS()
    store = _FakeStore()
    caching = CachingTTS(wrapped, cache_key_prefix="test:v1", store=store)

    audio = await _collect_bytes(caching, "Hello, welcome to Demo Clinic!")
    await asyncio.sleep(0.02)  # let the fire-and-forget cache write task run

    assert wrapped.call_count == 1
    assert audio  # some audio was actually produced on the miss path
    assert store.puts == 1
    key = cache_key_for("test:v1", "Hello, welcome to Demo Clinic!")
    assert key in store.data and store.data[key]


@pytest.mark.asyncio
async def test_second_call_with_same_text_hits_cache():
    wrapped = _FakeTTS()
    store = _FakeStore()
    caching = CachingTTS(wrapped, cache_key_prefix="test:v1", store=store)

    first_audio = await _collect_bytes(caching, "same greeting")
    await asyncio.sleep(0.02)
    assert wrapped.call_count == 1

    second_audio = await _collect_bytes(caching, "same greeting")
    assert wrapped.call_count == 1, "a cache hit must not call the underlying TTS again"
    assert second_audio == first_audio


@pytest.mark.asyncio
async def test_different_text_is_a_separate_cache_entry():
    wrapped = _FakeTTS()
    store = _FakeStore()
    caching = CachingTTS(wrapped, cache_key_prefix="test:v1", store=store)

    await _collect_bytes(caching, "greeting one")
    await _collect_bytes(caching, "greeting two")
    await asyncio.sleep(0.02)

    assert wrapped.call_count == 2
    assert store.puts == 2


def test_stream_is_an_uncached_passthrough_to_the_wrapped_tts():
    wrapped = _FakeTTS()  # declares streaming=False, doesn't override stream()
    store = _FakeStore()
    caching = CachingTTS(wrapped, cache_key_prefix="test:v1", store=store)

    with pytest.raises(NotImplementedError):
        caching.stream()
    with pytest.raises(NotImplementedError):
        wrapped.stream()


def test_maybe_wrap_with_cache_skips_when_object_storage_not_configured(monkeypatch):
    monkeypatch.setattr(tts_cache_module, "_store_configured", False)
    monkeypatch.setattr(tts_cache_module, "_store_singleton", None)
    monkeypatch.delenv("OBJECT_STORAGE_BUCKET", raising=False)

    wrapped = _FakeTTS()
    result = maybe_wrap_with_cache(wrapped, provider="sarvam", language="hi-IN", params={})
    assert result is wrapped


def test_maybe_wrap_with_cache_wraps_when_object_storage_configured(monkeypatch):
    monkeypatch.setattr(tts_cache_module, "_store_configured", False)
    monkeypatch.setattr(tts_cache_module, "_store_singleton", None)
    monkeypatch.setenv("OBJECT_STORAGE_BUCKET", "test-bucket")
    monkeypatch.setenv("OBJECT_STORAGE_ENDPOINT_URL", "http://localhost:9000")

    wrapped = _FakeTTS()
    result = maybe_wrap_with_cache(wrapped, provider="sarvam", language="hi-IN", params={"speaker": "anushka"})
    assert isinstance(result, CachingTTS)
    assert result.sample_rate == wrapped.sample_rate
