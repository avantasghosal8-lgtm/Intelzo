"""Offline tests for the mid-call language-adaptation helper (agent.py's
`detect_indic_language`) — pure function, no network, no LiveKit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from agent import detect_indic_language  # noqa: E402


def test_tamil_script_detected():
    assert detect_indic_language("என் மகன் அர்ஜுன், எட்டு வயசு") == "ta-IN"


def test_devanagari_detected():
    assert detect_indic_language("मेरा बेटा आठ साल का है") == "hi-IN"


def test_latin_text_returns_none():
    # Romanized code-mix ("Tanglish") stays on the call's current voice —
    # detection only flips on native script.
    assert detect_indic_language("unga phone number sollunga") is None
    assert detect_indic_language("Hi, I want to book a trial class") is None


def test_mixed_script_picks_dominant():
    # A Tamil sentence quoting one Hindi word stays Tamil.
    assert detect_indic_language("வணக்கம் நமஸ்தே என் பெயர் அர்ஜுன் வயசு எட்டு") == "ta-IN"


def test_empty_returns_none():
    assert detect_indic_language("") is None
