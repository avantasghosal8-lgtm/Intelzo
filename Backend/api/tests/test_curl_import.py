"""Unit tests for app/curl_import.py (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §3e)."""

from __future__ import annotations

import pytest

from app.curl_import import CurlParseError, parse_curl


def test_parses_simple_get():
    op = parse_curl("curl https://api.example.test/v1/rooms")
    assert op["method"] == "GET"
    assert op["url"] == "https://api.example.test/v1/rooms"
    assert op["body_mode"] == "none"


def test_parses_headers_and_explicit_method():
    op = parse_curl(
        'curl -X GET "https://api.example.test/v1/rooms" -H "Authorization: Bearer tok123" -H "X-Client: intelzo"'
    )
    assert op["headers"]["Authorization"] == "Bearer tok123"
    assert op["headers"]["X-Client"] == "intelzo"


def test_infers_post_from_data_flag():
    op = parse_curl("curl https://api.example.test/v1/bookings -d '{\"room\": \"deluxe\"}'")
    assert op["method"] == "POST"
    assert op["body_mode"] == "json"
    assert op["body"] == {"room": "deluxe"}


def test_non_json_data_becomes_raw_body():
    op = parse_curl("curl https://api.example.test/v1/bookings -d 'room=deluxe&nights=2'")
    assert op["body_mode"] == "raw"
    assert op["body_raw"] == "room=deluxe&nights=2"


def test_handles_backslash_continued_multiline_curl():
    command = (
        "curl -X POST https://api.example.test/v1/bookings \\\n"
        "  -H 'Content-Type: application/json' \\\n"
        "  -d '{\"room\": \"deluxe\"}'"
    )
    op = parse_curl(command)
    assert op["method"] == "POST"
    assert op["headers"]["Content-Type"] == "application/json"
    assert op["body"] == {"room": "deluxe"}


def test_ignores_unmodeled_flags():
    op = parse_curl("curl -s -L --compressed https://api.example.test/v1/rooms")
    assert op["url"] == "https://api.example.test/v1/rooms"


def test_raises_on_missing_url():
    with pytest.raises(CurlParseError, match="no URL"):
        parse_curl("curl -X GET")


def test_raises_on_unparseable_shell_syntax():
    with pytest.raises(CurlParseError):
        parse_curl("curl https://api.example.test/v1/rooms -H 'unterminated")
