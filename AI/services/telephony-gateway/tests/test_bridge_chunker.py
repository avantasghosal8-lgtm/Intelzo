"""Unit tests for MulawChunker — the agent-audio batching that stopped the
stuttering voice (one playAudio message per 10ms frame over a tunneled
WebSocket broke up audibly under jitter, live 2026-07-13)."""

from telephony_gateway.bridge import MulawChunker


def test_accumulates_until_chunk_size():
    c = MulawChunker(chunk_bytes=100)
    assert c.add(b"a" * 40) == []
    assert c.add(b"b" * 40) == []
    chunks = c.add(b"c" * 40)
    assert len(chunks) == 1
    assert len(chunks[0]) == 100
    assert chunks[0] == b"a" * 40 + b"b" * 40 + b"c" * 20


def test_large_input_yields_multiple_chunks_in_order():
    c = MulawChunker(chunk_bytes=10)
    chunks = c.add(bytes(range(25)))
    assert [len(ch) for ch in chunks] == [10, 10]
    assert chunks[0] == bytes(range(10))
    assert chunks[1] == bytes(range(10, 20))
    assert c.flush() == bytes(range(20, 25))


def test_flush_empties_and_returns_none_when_empty():
    c = MulawChunker(chunk_bytes=10)
    assert c.flush() is None
    c.add(b"xyz")
    assert c.flush() == b"xyz"
    assert c.flush() is None


def test_default_chunk_is_200ms_of_8khz_mulaw():
    assert MulawChunker()._chunk_bytes == 1600
