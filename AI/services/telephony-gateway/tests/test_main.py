import json

import pytest
from fastapi.testclient import TestClient

from telephony_gateway import main as main_module
from telephony_gateway.settings import settings


@pytest.fixture
def client():
    return TestClient(main_module.app)


def test_healthz(client):
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_answer_returns_501_when_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    resp = client.post(
        "/plivo/answer",
        data={"CallUUID": "call-1", "From": "+911234567890", "To": "+919876543210", "Direction": "inbound"},
    )
    assert resp.status_code == 501


def test_answer_uses_request_host_when_https_proxied(client, monkeypatch):
    """With redundant tunnels + Plivo fallback_answer_url, each tunnel must
    answer with a stream URL pointing at itself — a static PUBLIC_BASE_URL
    would name a tunnel that may be the one that just died."""
    monkeypatch.setattr(settings, "public_base_url", "https://gateway.example.com")
    resp = client.post(
        "/plivo/answer",
        data={"CallUUID": "call-1", "From": "+911234567890", "To": "+919876543210", "Direction": "inbound"},
        headers={"host": "backup-tunnel.trycloudflare.com", "x-forwarded-proto": "https"},
    )
    assert resp.status_code == 200
    assert "wss://backup-tunnel.trycloudflare.com/plivo/stream?" in resp.text
    assert 'statusCallbackUrl="https://backup-tunnel.trycloudflare.com/plivo/status"' in resp.text


def test_answer_returns_stream_xml(client, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://gateway.example.com")
    resp = client.post(
        "/plivo/answer",
        data={"CallUUID": "call-1", "From": "+911234567890", "To": "+919876543210", "Direction": "inbound"},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/xml")
    body = resp.text
    assert "<Stream" in body
    assert "wss://gateway.example.com/plivo/stream?" in body
    assert "call_uuid=call-1" in body
    assert "from=%2B911234567890" in body


def test_answer_passes_through_call_id_query_param(client, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "https://gateway.example.com")
    resp = client.post(
        "/plivo/answer?call_id=abc-123",
        data={"CallUUID": "call-1", "From": "+911234567890", "To": "+919876543210", "Direction": "outbound"},
    )
    assert resp.status_code == 200
    assert "call_id=abc-123" in resp.text


def test_status_logs_and_acks(client):
    resp = client.post(
        "/plivo/status",
        data={"Event": "started", "CallUUID": "call-1", "StatusReason": "completed"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}


def test_stream_closes_when_livekit_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "livekit_url", "")
    monkeypatch.setattr(settings, "livekit_api_key", "")
    monkeypatch.setattr(settings, "livekit_api_secret", "")
    with client.websocket_connect("/plivo/stream?call_uuid=call-1&from=%2B91&to=%2B92&direction=inbound") as ws:
        with pytest.raises(Exception):
            # Server closes immediately with code 1011 — starlette surfaces
            # this as the receive raising rather than a clean read.
            ws.receive_text()


def test_stream_bridges_media_events_to_bridge(client, monkeypatch):
    monkeypatch.setattr(settings, "livekit_url", "ws://localhost:7880")
    monkeypatch.setattr(settings, "livekit_api_key", "test-key")
    monkeypatch.setattr(settings, "livekit_api_secret", "test-secret")

    created_rooms = []
    pushed_audio = []

    async def fake_create_pstn_room(**kwargs):
        created_rooms.append(kwargs)

    class FakeBridge:
        def __init__(self, on_agent_audio):
            self.on_agent_audio = on_agent_audio

        async def connect(self, *, livekit_url, token):
            return None

        async def push_caller_audio(self, payload):
            pushed_audio.append(payload)

        async def disconnect(self):
            return None

    monkeypatch.setattr(main_module, "create_pstn_room", fake_create_pstn_room)
    monkeypatch.setattr(main_module, "RoomBridge", FakeBridge)

    with client.websocket_connect(
        "/plivo/stream?call_uuid=call-42&from=%2B911111111111&to=%2B912222222222&direction=inbound"
    ) as ws:
        media_payload = "AAEC"  # base64 of b"\x00\x01\x02"
        ws.send_text(json.dumps({"event": "media", "media": {"track": "inbound", "payload": media_payload}}))
        ws.send_text(json.dumps({"event": "stop", "streamId": "s1"}))

    assert len(created_rooms) == 1
    assert created_rooms[0]["entry_point"] == "+912222222222"
    assert created_rooms[0]["room_name"] == "pstn-call-42"
    assert len(pushed_audio) == 1
    assert pushed_audio[0] == bytes([0, 1, 2])


def test_stream_entry_point_is_from_number_for_outbound(client, monkeypatch):
    monkeypatch.setattr(settings, "livekit_url", "ws://localhost:7880")
    monkeypatch.setattr(settings, "livekit_api_key", "test-key")
    monkeypatch.setattr(settings, "livekit_api_secret", "test-secret")

    created_rooms = []

    async def fake_create_pstn_room(**kwargs):
        created_rooms.append(kwargs)

    class FakeBridge:
        def __init__(self, on_agent_audio):
            pass

        async def connect(self, *, livekit_url, token):
            return None

        async def push_caller_audio(self, payload):
            return None

        async def disconnect(self):
            return None

    monkeypatch.setattr(main_module, "create_pstn_room", fake_create_pstn_room)
    monkeypatch.setattr(main_module, "RoomBridge", FakeBridge)

    with client.websocket_connect(
        "/plivo/stream?call_uuid=call-7&from=%2B913333333333&to=%2B914444444444&direction=outbound&call_id=call-row-1"
    ) as ws:
        ws.send_text(json.dumps({"event": "stop", "streamId": "s1"}))

    assert created_rooms[0]["entry_point"] == "+913333333333"
    assert created_rooms[0]["call_id"] == "call-row-1"
    assert created_rooms[0]["direction"] == "outbound"
