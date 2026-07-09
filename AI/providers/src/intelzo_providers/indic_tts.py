"""IndicTTS: a livekit-agents TTS plugin for our self-hosted Piper-based
Indic TTS service (AI/services/indic-tts).

Unlike the sarvam/whisper providers in pipeline.py, this isn't wrapping an
existing livekit-agents plugin — piper-tts ships its own ready-made Flask
HTTP server (`piper.http_server`), so this class is a thin ChunkedStream
adapter over that server's `POST /` endpoint, following the same
tts.TTS/tts.ChunkedStream/tts.AudioEmitter pattern livekit-plugins-openai's
non-streaming TTS uses (see its AudioChunkedStream._run for the reference
implementation this mirrors).

Licensing note: the `piper-tts` PyPI package is GPL-3.0-or-later (the
OHF-voice/piper1-gpl fork, not the original MIT rhasspy/piper — see
AI/services/indic-tts/README.md and TODO.md at the repo root). Run as an
isolated backend microservice, called over HTTP, not linked into this
codebase — pending explicit legal sign-off before production use.
"""

from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions
from livekit.agents import tts as tts_base

# Infra-level config, same pattern as _WHISPER_SERVICE_URL in pipeline.py —
# which voice/language the service serves is fixed by which Piper voice
# model it was started with (AI/services/indic-tts), not chosen per-request.
_INDIC_TTS_SERVICE_URL = os.environ.get("INDIC_TTS_SERVICE_URL", "http://localhost:8002")

_SAMPLE_RATE = 22050  # matches hi_IN-pratham-medium's config (medium quality)
_NUM_CHANNELS = 1


class IndicTTS(tts_base.TTS):
    def __init__(self, *, base_url: str | None = None, **extra_params: Any) -> None:
        super().__init__(
            capabilities=tts_base.TTSCapabilities(streaming=False),
            sample_rate=_SAMPLE_RATE,
            num_channels=_NUM_CHANNELS,
        )
        self._base_url = base_url or _INDIC_TTS_SERVICE_URL
        self._extra_params = extra_params

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts_base.ChunkedStream:
        return _IndicTTSChunkedStream(tts=self, input_text=text, conn_options=conn_options)


class _IndicTTSChunkedStream(tts_base.ChunkedStream):
    def __init__(self, *, tts: IndicTTS, input_text: str, conn_options: APIConnectOptions) -> None:
        super().__init__(tts=tts, input_text=input_text, conn_options=conn_options)
        self._tts: IndicTTS = tts

    async def _run(self, output_emitter: tts_base.AudioEmitter) -> None:
        payload: dict[str, Any] = {"text": self.input_text, **self._tts._extra_params}
        async with httpx.AsyncClient(
            base_url=self._tts._base_url, timeout=self._conn_options.timeout
        ) as client:
            resp = await client.post("/", json=payload)
            resp.raise_for_status()

            output_emitter.initialize(
                request_id=str(uuid.uuid4()),
                sample_rate=self._tts.sample_rate,
                num_channels=_NUM_CHANNELS,
                mime_type="audio/wav",
            )
            output_emitter.push(resp.content)
            output_emitter.flush()
