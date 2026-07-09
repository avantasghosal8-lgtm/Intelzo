"""μ-law codec + sinc-based resampling for the Plivo↔LiveKit audio bridge.

Deliberately dependency-free for the μ-law codec rather than reaching for
stdlib `audioop` — `audioop` was removed from the standard library in Python
3.13 (PEP 594) and this repo's services span >=3.10, so a stdlib-audioop
implementation would silently break on newer interpreters. The μ-law
transcode below is the textbook ITU-T G.711 reference algorithm (same one
Asterisk/Sun's classic g711.c use) — well-understood, easy to verify against
known sample pairs.

Resampling (Phase 7 TODO burn-down, 2026-07-05) uses `soxr` (libsoxr's
Python bindings — the same resampler ffmpeg/sox itself uses for its
highest-quality mode), replacing an earlier repeat-based upsample /
averaging-based downsample placeholder that was adequate for correctness
testing but audibly worse than necessary for STT accuracy (naive averaging
is a crude low-pass filter with no anti-aliasing stopband control; naive
repetition introduces high-frequency images a sinc-based filter removes).
`upsample_pcm16`/`downsample_pcm16` keep their original signatures
(`factor`, not explicit sample rates) so `bridge.py`'s call sites needed no
changes — `factor` here is just the ratio soxr resamples across, not tied
to any particular absolute rate.
"""

from __future__ import annotations

import struct

import numpy as np
import soxr

_BIAS = 0x84
_CLIP = 32635


def linear_to_ulaw_sample(sample: int) -> int:
    """One 16-bit signed PCM sample -> one 8-bit μ-law byte."""
    sign = 0
    if sample < 0:
        sign = 0x80
        sample = -sample
    if sample > _CLIP:
        sample = _CLIP
    sample += _BIAS

    exponent = 7
    for exp_mask in (0x4000, 0x2000, 0x1000, 0x0800, 0x0400, 0x0200, 0x0100):
        if sample & exp_mask:
            break
        exponent -= 1

    mantissa = (sample >> (exponent + 3)) & 0x0F
    return ~(sign | (exponent << 4) | mantissa) & 0xFF


def ulaw_to_linear_sample(ulaw: int) -> int:
    """One 8-bit μ-law byte -> one 16-bit signed PCM sample."""
    ulaw = ~ulaw & 0xFF
    sign = ulaw & 0x80
    exponent = (ulaw >> 4) & 0x07
    mantissa = ulaw & 0x0F
    sample = ((mantissa << 3) + _BIAS) << exponent
    sample -= _BIAS
    return -sample if sign else sample


def ulaw_bytes_to_pcm16(data: bytes) -> bytes:
    """μ-law byte string -> 16-bit signed little-endian PCM byte string."""
    samples = [ulaw_to_linear_sample(b) for b in data]
    return struct.pack(f"<{len(samples)}h", *samples)


def pcm16_to_ulaw_bytes(data: bytes) -> bytes:
    """16-bit signed little-endian PCM byte string -> μ-law byte string."""
    count = len(data) // 2
    samples = struct.unpack(f"<{count}h", data[: count * 2])
    return bytes(linear_to_ulaw_sample(s) for s in samples)


def _resample_pcm16(data: bytes, in_rate: int, out_rate: int) -> bytes:
    count = len(data) // 2
    samples = np.frombuffer(data[: count * 2], dtype="<i2")
    resampled = soxr.resample(samples.astype(np.float32), in_rate, out_rate, quality="HQ")
    clipped = np.clip(np.round(resampled), -32768, 32767).astype("<i2")
    return clipped.tobytes()


def upsample_pcm16(data: bytes, factor: int) -> bytes:
    """8kHz -> 48kHz (factor=6), sinc-interpolated — `factor` is a ratio, not
    tied to any particular absolute sample rate (see module docstring)."""
    return _resample_pcm16(data, 1, factor)


def downsample_pcm16(data: bytes, factor: int) -> bytes:
    """48kHz -> 8kHz (factor=6), sinc-filtered with proper anti-aliasing —
    `factor` is a ratio, not tied to any particular absolute sample rate."""
    return _resample_pcm16(data, factor, 1)
