"""LiveKit room bridge: joins a room as a plain participant, publishes an
audio track fed by the caller's PSTN audio, and forwards the agent's
published audio back out. Structurally real (uses the actual `livekit.rtc`
client the same way AI/agent's own pipeline does) but **not live-verified
this session** — no running LiveKit server in this sandbox (document/Phases/
phase-4-telephony-and-sip.md's status note), same honest-stub posture as
Phase 3's /test-agent.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from livekit import api as lk_api
from livekit import rtc

from . import audio_codec

logger = logging.getLogger("telephony_gateway.bridge")

_PSTN_SAMPLE_RATE = 8000
_LIVEKIT_SAMPLE_RATE = 48000
_RESAMPLE_FACTOR = _LIVEKIT_SAMPLE_RATE // _PSTN_SAMPLE_RATE  # 6


async def create_pstn_room(
    *,
    livekit_url: str,
    api_key: str,
    api_secret: str,
    room_name: str,
    entry_point: str,
    caller_id: str,
    callee_id: str,
    direction: str = "inbound",
    call_id: str | None = None,
) -> None:
    """Explicitly creates the room with metadata *before* anyone joins — the
    mechanism real per-call routing depends on (agent.py's
    `CallContext.from_room()` reads exactly this shape). `call_id`, when
    present, is the Call row Backend/api's `/outbound-calls` already created
    before Plivo ever rang — carrying it through lets the agent attach to
    that same row instead of creating a duplicate one."""
    import json

    metadata = {
        "entry_point": entry_point,
        "caller_id": caller_id,
        "callee_id": callee_id,
        "direction": direction,
    }
    if call_id:
        metadata["call_id"] = call_id

    async with lk_api.LiveKitAPI(livekit_url, api_key, api_secret) as lk:
        await lk.room.create_room(lk_api.CreateRoomRequest(name=room_name, metadata=json.dumps(metadata)))


class RoomBridge:
    """One instance per active PSTN call. `on_agent_audio` is called with
    μ-law/8kHz bytes any time the agent's track produces a frame — the
    caller wires this to send `playAudio` events back over the Plivo
    WebSocket."""

    def __init__(self, on_agent_audio: Callable[[bytes], Awaitable[None]]) -> None:
        self._room = rtc.Room()
        self._source = rtc.AudioSource(sample_rate=_LIVEKIT_SAMPLE_RATE, num_channels=1)
        self._on_agent_audio = on_agent_audio
        self._agent_audio_task: asyncio.Task | None = None
        self._room.on("track_subscribed", self._on_track_subscribed)

    async def connect(self, *, livekit_url: str, token: str) -> None:
        await self._room.connect(livekit_url, token, options=rtc.RoomOptions(auto_subscribe=True))
        track = rtc.LocalAudioTrack.create_audio_track("pstn-caller-audio", self._source)
        # SOURCE_MICROPHONE is load-bearing: AgentSession's room input only
        # attaches audio from microphone-sourced tracks — published without
        # it, the agent never hears the caller (found live 2026-07-12:
        # greeting played, then one-way deafness; agent logged "input stream
        # detached, source: SOURCE_UNKNOWN, accepted_sources:
        # ['SOURCE_MICROPHONE']").
        await self._room.local_participant.publish_track(
            track, rtc.TrackPublishOptions(source=rtc.TrackSource.SOURCE_MICROPHONE)
        )

    async def disconnect(self) -> None:
        if self._agent_audio_task is not None:
            self._agent_audio_task.cancel()
        await self._room.disconnect()

    async def push_caller_audio(self, mulaw_payload: bytes) -> None:
        """Caller's PSTN audio (μ-law, 8kHz) -> LiveKit room (PCM16, 48kHz)."""
        pcm16_8k = audio_codec.ulaw_bytes_to_pcm16(mulaw_payload)
        pcm16_48k = audio_codec.upsample_pcm16(pcm16_8k, _RESAMPLE_FACTOR)
        samples_per_channel = len(pcm16_48k) // 2
        if samples_per_channel == 0:
            return
        frame = rtc.AudioFrame(
            data=pcm16_48k,
            sample_rate=_LIVEKIT_SAMPLE_RATE,
            num_channels=1,
            samples_per_channel=samples_per_channel,
        )
        await self._source.capture_frame(frame)

    def _on_track_subscribed(
        self,
        track: rtc.Track,
        publication: rtc.RemoteTrackPublication,
        participant: rtc.RemoteParticipant,
    ) -> None:
        if track.kind != rtc.TrackKind.KIND_AUDIO:
            return
        logger.info("subscribed to agent audio track from participant=%s", participant.identity)
        self._agent_audio_task = asyncio.create_task(self._pump_agent_audio(track))

    async def _pump_agent_audio(self, track: rtc.Track) -> None:
        """Agent's audio (PCM16, 48kHz) -> PSTN (μ-law, 8kHz) -> callback."""
        stream = rtc.AudioStream(track, sample_rate=_LIVEKIT_SAMPLE_RATE, num_channels=1)
        try:
            async for event in stream:
                frame = event.frame
                pcm16_8k = audio_codec.downsample_pcm16(bytes(frame.data), _RESAMPLE_FACTOR)
                mulaw = audio_codec.pcm16_to_ulaw_bytes(pcm16_8k)
                await self._on_agent_audio(mulaw)
        except asyncio.CancelledError:
            pass
        finally:
            await stream.aclose()
