import base64
import json

from telephony_gateway import plivo_protocol


def test_parse_start_event():
    raw = json.dumps(
        {
            "event": "start",
            "sequenceNumber": 1,
            "start": {
                "callId": "call-123",
                "streamId": "stream-abc",
                "accountId": "acct-xyz",
                "tracks": ["inbound"],
                "mediaFormat": {"encoding": "audio/x-mulaw", "sampleRate": 8000},
            },
        }
    )
    event = plivo_protocol.parse_event(raw)
    assert isinstance(event, plivo_protocol.StartEvent)
    assert event.call_id == "call-123"
    assert event.stream_id == "stream-abc"
    assert event.encoding == "audio/x-mulaw"
    assert event.sample_rate == 8000


def test_parse_media_event_decodes_base64_payload():
    payload = b"\x00\x01\x02\x03"
    raw = json.dumps(
        {
            "event": "media",
            "media": {"track": "inbound", "payload": base64.b64encode(payload).decode()},
        }
    )
    event = plivo_protocol.parse_event(raw)
    assert isinstance(event, plivo_protocol.MediaEvent)
    assert event.track == "inbound"
    assert event.payload == payload


def test_parse_dtmf_event():
    raw = json.dumps({"event": "dtmf", "dtmf": {"digit": "5"}})
    event = plivo_protocol.parse_event(raw)
    assert isinstance(event, plivo_protocol.DtmfEvent)
    assert event.digit == "5"


def test_parse_stop_event():
    raw = json.dumps({"event": "stop", "streamId": "stream-abc"})
    event = plivo_protocol.parse_event(raw)
    assert isinstance(event, plivo_protocol.StopEvent)
    assert event.stream_id == "stream-abc"


def test_parse_unknown_event_does_not_raise():
    raw = json.dumps({"event": "playedStream", "streamId": "stream-abc", "name": "greeting"})
    event = plivo_protocol.parse_event(raw)
    assert isinstance(event, plivo_protocol.UnknownEvent)
    assert event.event == "playedStream"


def test_build_play_audio_roundtrips_payload():
    payload = b"\x10\x20\x30"
    msg = json.loads(plivo_protocol.build_play_audio(payload))
    assert msg["event"] == "playAudio"
    assert msg["media"]["contentType"] == "audio/x-mulaw"
    assert msg["media"]["sampleRate"] == 8000
    assert base64.b64decode(msg["media"]["payload"]) == payload


def test_build_checkpoint():
    msg = json.loads(plivo_protocol.build_checkpoint("stream-1", "greeting-done"))
    assert msg == {"event": "checkpoint", "streamId": "stream-1", "name": "greeting-done"}


def test_build_clear_audio():
    msg = json.loads(plivo_protocol.build_clear_audio("stream-1"))
    assert msg == {"event": "clearAudio", "streamId": "stream-1"}


def test_build_send_dtmf():
    msg = json.loads(plivo_protocol.build_send_dtmf("123#"))
    assert msg == {"event": "sendDTMF", "dtmf": "123#"}


def test_build_answer_xml_contains_stream_and_callback():
    xml = plivo_protocol.build_answer_xml(
        stream_url="wss://gateway.example.com/plivo/stream?call_uuid=abc",
        status_callback_url="https://gateway.example.com/plivo/status",
    )
    assert "<Response>" in xml
    assert 'bidirectional="true"' in xml
    assert 'keepCallAlive="true"' in xml
    assert "wss://gateway.example.com/plivo/stream?call_uuid=abc" in xml
    assert 'statusCallbackUrl="https://gateway.example.com/plivo/status"' in xml
