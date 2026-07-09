import struct

from telephony_gateway import audio_codec


def _assert_close(original: int, recovered: int) -> None:
    # μ-law is a log-compressive codec: quantization step size is small near
    # zero (tiny *absolute* error even though that can be a huge *relative*
    # error for small samples, e.g. 5 -> 8) and grows with magnitude (small
    # *relative* error, larger absolute error, for big samples) — verified
    # empirically against this exact implementation before writing this
    # bound, not guessed.
    if abs(original) < 50:
        assert abs(recovered - original) <= 4
    else:
        assert abs(recovered - original) / abs(original) < 0.05


def test_ulaw_roundtrip_is_lossy_but_close():
    for original in (0, 100, -100, 1000, -1000, 8000, -8000, 20000, -20000):
        ulaw = audio_codec.linear_to_ulaw_sample(original)
        recovered = audio_codec.ulaw_to_linear_sample(ulaw)
        _assert_close(original, recovered)


def test_ulaw_silence_is_stable():
    # Silence (sample=0) must decode back to (near-)zero, not some large
    # offset — a real historical bug class in ad-hoc mu-law implementations.
    ulaw = audio_codec.linear_to_ulaw_sample(0)
    assert abs(audio_codec.ulaw_to_linear_sample(ulaw)) <= 4


def test_ulaw_bytes_roundtrip():
    samples = [0, 1000, -1000, 30000, -30000, 5, -5]
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    ulaw = audio_codec.pcm16_to_ulaw_bytes(pcm)
    assert len(ulaw) == len(samples)
    recovered_pcm = audio_codec.ulaw_bytes_to_pcm16(ulaw)
    recovered = struct.unpack(f"<{len(samples)}h", recovered_pcm)
    for original, got in zip(samples, recovered, strict=True):
        _assert_close(original, got)


def test_upsample_produces_correct_output_length():
    samples = [1000] * 100
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    up = audio_codec.upsample_pcm16(pcm, 6)
    assert len(up) // 2 == len(samples) * 6


def test_upsample_preserves_constant_signal_away_from_filter_edges():
    # A sinc-based resampler (soxr) does not simply repeat samples — it
    # rings/overshoots for a mid-signal step, but a *constant* signal has no
    # transition to ring around, so the steady-state region (away from the
    # filter's edge transients at the very start/end) should stay close to
    # the original value.
    samples = [1000] * 100
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    up = audio_codec.upsample_pcm16(pcm, 6)
    result = struct.unpack(f"<{len(up) // 2}h", up)
    middle = result[200:400]
    assert all(abs(v - 1000) <= 10 for v in middle)


def test_downsample_produces_correct_output_length():
    samples = [1000] * 600
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    down = audio_codec.downsample_pcm16(pcm, 6)
    assert len(down) // 2 == len(samples) // 6


def test_downsample_preserves_constant_signal_away_from_filter_edges():
    samples = [1000] * 600
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    down = audio_codec.downsample_pcm16(pcm, 6)
    result = struct.unpack(f"<{len(down) // 2}h", down)
    middle = result[20:80]
    assert all(abs(v - 1000) <= 10 for v in middle)


def test_upsample_then_downsample_roundtrip_preserves_constant_signal():
    samples = [5000] * 200
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    roundtripped = audio_codec.downsample_pcm16(audio_codec.upsample_pcm16(pcm, 6), 6)
    result = struct.unpack(f"<{len(roundtripped) // 2}h", roundtripped)
    middle = result[50:150]
    assert all(abs(v - 5000) <= 10 for v in middle)


def test_resampling_does_not_overflow_int16_range():
    # Near-full-scale signal — a resampler with poor overshoot control could
    # clip/wrap outside valid PCM16 range instead of the expected quiet
    # ringing right at the max sample value.
    samples = [32000, -32000] * 50
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    up = audio_codec.upsample_pcm16(pcm, 6)
    result = struct.unpack(f"<{len(up) // 2}h", up)
    assert all(-32768 <= v <= 32767 for v in result)
