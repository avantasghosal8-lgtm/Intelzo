"""Telephony gateway — the only thing Plivo talks to for the media path
(document/Phases/phase-4-telephony-and-sip.md §4.1).

Routes:
  POST /plivo/answer   — Plivo's answer_url (form-encoded CallUUID/From/To/
                         Direction); returns the Stream XML pointing back at
                         this gateway's own WebSocket route.
  POST /plivo/status   — Plivo's stream statusCallbackUrl (started/stopped/
                         failed); logged, since the agent (not the gateway)
                         owns the Call row lifecycle via Backend/api's
                         existing /internal/calls endpoints.
  WS   /plivo/stream   — the bidirectional audio stream itself: creates the
                         LiveKit room (with routing metadata) on the first
                         `start` event, bridges audio both ways for the
                         call's duration, tears down on `stop`/disconnect.
"""

from __future__ import annotations

import logging
import os
import uuid
from urllib.parse import urlencode

from fastapi import FastAPI, Request, Response, WebSocket, WebSocketDisconnect
from livekit import api as lk_api
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import plivo_protocol
from .bridge import RoomBridge, create_pstn_room
from .metrics import active_streams
from .settings import settings

logger = logging.getLogger("telephony_gateway")

# Same date-rotated local log as AI/agent (set INTELZO_LOG_DIR to enable) —
# the gateway's view (answer webhooks, stream lifecycles, dropped chunks)
# is half the story when debugging a call.
_log_dir = os.environ.get("INTELZO_LOG_DIR", "")
if _log_dir:
    from logging.handlers import TimedRotatingFileHandler
    from pathlib import Path

    Path(_log_dir).mkdir(parents=True, exist_ok=True)
    _fh = TimedRotatingFileHandler(
        Path(_log_dir) / "telephony-gateway.log", when="midnight", backupCount=14, encoding="utf-8"
    )
    _fh.setLevel(logging.INFO)
    _fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(_fh)

app = FastAPI(title="Intelzo Telephony Gateway")


@app.get("/healthz")
async def healthz() -> dict[str, bool]:
    return {"ok": True}


@app.get("/metrics")
async def prometheus_metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/plivo/answer")
async def plivo_answer(request: Request, call_id: str | None = None) -> Response:
    form = await request.form()
    call_uuid = str(form.get("CallUUID", uuid.uuid4().hex))
    from_number = str(form.get("From", ""))
    to_number = str(form.get("To", ""))
    direction = str(form.get("Direction", "inbound"))

    # Prefer the host this request actually arrived on (an HTTPS-proxied
    # request carries x-forwarded-proto, e.g. a cloudflared tunnel) — with
    # redundant tunnels + Plivo's fallback_answer_url, each tunnel must
    # answer with a stream URL pointing at *itself*, not at a static
    # PUBLIC_BASE_URL that may name the tunnel that just died (live
    # 2026-07-12: single-tunnel blips killed calls mid-window). Plain
    # unproxied requests (tests, local curl) keep the configured fallback.
    request_host = request.headers.get("host", "")
    if request.headers.get("x-forwarded-proto") == "https" and request_host:
        base_url = f"https://{request_host}"
    elif settings.public_base_url:
        base_url = settings.public_base_url
    else:
        logger.error("PUBLIC_BASE_URL is not configured — cannot build a stream URL for Plivo")
        return Response(status_code=501, content="telephony gateway is not fully configured")

    # E.164 numbers carry a literal '+' — must be percent-encoded, not
    # dropped in as a raw string, or a URL parser downstream may read it as
    # a space (the traditional application/x-www-form-urlencoded meaning).
    query: dict[str, str] = {"call_uuid": call_uuid, "from": from_number, "to": to_number, "direction": direction}
    if call_id:
        query["call_id"] = call_id
    stream_base = base_url.replace("https://", "wss://").replace("http://", "ws://")
    stream_url = f"{stream_base}/plivo/stream?{urlencode(query)}"
    status_callback_url = f"{base_url}/plivo/status"

    xml = plivo_protocol.build_answer_xml(stream_url=stream_url, status_callback_url=status_callback_url)
    return Response(content=xml, media_type="text/xml")


@app.post("/plivo/status")
async def plivo_status(request: Request) -> dict[str, bool]:
    form = await request.form()
    logger.info(
        "stream status event=%s call_uuid=%s reason=%s",
        form.get("Event"),
        form.get("CallUUID"),
        form.get("StatusReason"),
    )
    return {"ok": True}


@app.websocket("/plivo/stream")
async def plivo_stream(websocket: WebSocket) -> None:
    await websocket.accept()

    # Parsed manually rather than as FastAPI query-param arguments: `from`
    # (Plivo's own field name, carried through verbatim in the query string
    # built by /plivo/answer) isn't a valid Python identifier, and this
    # sidesteps needing to get `Query(alias=...)` behavior on a WebSocket
    # route exactly right.
    qp = websocket.query_params
    call_uuid = qp.get("call_uuid", "")
    from_ = qp.get("from", "")
    to = qp.get("to", "")
    direction = qp.get("direction", "inbound")
    call_id = qp.get("call_id")

    if not settings.livekit_url or not settings.livekit_api_key or not settings.livekit_api_secret:
        logger.error("LiveKit is not configured — closing stream for call_uuid=%s", call_uuid)
        await websocket.close(code=1011, reason="LiveKit is not configured for this deployment")
        return

    # Inbound: `to` is the tenant's own DID (the routing key). Outbound: `to`
    # is the external destination we dialed — the tenant's DID is `from`
    # (Backend/api's /outbound-calls sets it as caller-ID, a Plivo India
    # requirement anyway). Either way `entry_point` is always the tenant's
    # own registered number, matching telephony_endpoints.address.
    entry_point = from_ if direction == "outbound" else to
    room_name = f"pstn-{call_uuid}"

    try:
        await create_pstn_room(
            livekit_url=settings.livekit_url,
            api_key=settings.livekit_api_key,
            api_secret=settings.livekit_api_secret,
            room_name=room_name,
            entry_point=entry_point,
            caller_id=from_,
            callee_id=to,
            direction=direction,
            call_id=call_id,
        )
    except Exception:
        logger.exception("failed to create LiveKit room for call_uuid=%s", call_uuid)
        await websocket.close(code=1011, reason="failed to create the call room")
        return

    token = (
        lk_api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(f"pstn-bridge-{call_uuid[:8]}")
        .with_grants(lk_api.VideoGrants(room_join=True, room=room_name))
        .to_jwt()
    )

    async def _send_playaudio(mulaw_payload: bytes) -> None:
        await websocket.send_text(plivo_protocol.build_play_audio(mulaw_payload))

    bridge = RoomBridge(on_agent_audio=_send_playaudio)
    try:
        await bridge.connect(livekit_url=settings.livekit_url, token=token)
    except Exception:
        logger.exception("failed to connect the audio bridge for call_uuid=%s", call_uuid)
        await websocket.close(code=1011, reason="failed to connect the call bridge")
        return

    active_streams.inc()
    try:
        while True:
            raw = await websocket.receive_text()
            event = plivo_protocol.parse_event(raw)

            if isinstance(event, plivo_protocol.MediaEvent):
                await bridge.push_caller_audio(event.payload)
            elif isinstance(event, plivo_protocol.DtmfEvent):
                # DTMF-triggered in-call transfer needs live flow-engine
                # execution, which isn't wired up yet (see TODO.md) — logged
                # so the mechanism exists once that lands, not silently
                # dropped.
                logger.info("dtmf digit=%s call_uuid=%s", event.digit, call_uuid)
            elif isinstance(event, plivo_protocol.StopEvent):
                break
    except WebSocketDisconnect:
        pass
    finally:
        active_streams.dec()
        await bridge.disconnect()
