"""Plivo bidirectional audio-streaming WebSocket protocol — pure parsing/
building functions, no I/O, so they're unit-testable without a real
WebSocket or Plivo account (document/Phases/phase-4-telephony-and-sip.md
§4.1). Verified against Plivo's own docs (Stream XML reference, stream
event protocol, play/checkpoint/clearAudio event references) during this
session — not live-verified against a real Plivo call (no test account).
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape, quoteattr


@dataclass
class StartEvent:
    call_id: str
    stream_id: str
    account_id: str | None
    encoding: str
    sample_rate: int


@dataclass
class MediaEvent:
    track: str
    payload: bytes  # decoded audio, still in the wire encoding (e.g. mulaw)


@dataclass
class DtmfEvent:
    digit: str


@dataclass
class StopEvent:
    stream_id: str | None


@dataclass
class UnknownEvent:
    event: str
    raw: dict[str, Any]


ParsedEvent = StartEvent | MediaEvent | DtmfEvent | StopEvent | UnknownEvent


def parse_event(raw: str | bytes) -> ParsedEvent:
    data = json.loads(raw)
    event = data.get("event")

    if event == "start":
        start = data.get("start", {})
        media_format = start.get("mediaFormat", {})
        return StartEvent(
            call_id=start.get("callId", ""),
            stream_id=start.get("streamId", ""),
            account_id=start.get("accountId"),
            encoding=media_format.get("encoding", "audio/x-mulaw"),
            sample_rate=int(media_format.get("sampleRate", 8000)),
        )

    if event == "media":
        media = data.get("media", {})
        payload_b64 = media.get("payload", "")
        return MediaEvent(track=media.get("track", "inbound"), payload=base64.b64decode(payload_b64) if payload_b64 else b"")

    if event == "dtmf":
        dtmf = data.get("dtmf", {})
        return DtmfEvent(digit=dtmf.get("digit", ""))

    if event == "stop":
        return StopEvent(stream_id=data.get("streamId"))

    return UnknownEvent(event=event or "", raw=data)


def build_play_audio(payload: bytes, *, content_type: str = "audio/x-mulaw", sample_rate: int = 8000) -> str:
    return json.dumps(
        {
            "event": "playAudio",
            "media": {
                "contentType": content_type,
                "sampleRate": sample_rate,
                "payload": base64.b64encode(payload).decode("ascii"),
            },
        }
    )


def build_checkpoint(stream_id: str, name: str) -> str:
    return json.dumps({"event": "checkpoint", "streamId": stream_id, "name": name})


def build_clear_audio(stream_id: str) -> str:
    return json.dumps({"event": "clearAudio", "streamId": stream_id})


def build_send_dtmf(digits: str) -> str:
    return json.dumps({"event": "sendDTMF", "dtmf": digits})


def build_answer_xml(*, stream_url: str, status_callback_url: str) -> str:
    """The XML Plivo's answer_url must return — a single bidirectional
    Stream pointed at this gateway (document/Phases/phase-4-telephony-and-sip.md
    §4.1). keepCallAlive="true" is required or the call ends the instant the
    stream starts; contentType is native telephony μ-law/8kHz so Plivo does
    no transcoding on its side.

    Both URLs must be XML-escaped: the stream URL carries urlencode()'d
    query params whose bare '&' separators are invalid XML — Plivo rejects
    the whole document with hangup cause "Invalid Answer XML" (found live
    on this codebase's first-ever real call, 2026-07-12)."""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response>"
        '<Stream bidirectional="true" keepCallAlive="true" '
        'contentType="audio/x-mulaw;rate=8000" '
        f"statusCallbackUrl={quoteattr(status_callback_url)}>"
        f"{escape(stream_url)}"
        "</Stream>"
        "</Response>"
    )
