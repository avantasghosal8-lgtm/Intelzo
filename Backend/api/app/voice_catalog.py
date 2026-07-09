"""Static per-provider voice catalog for the portal's voice picker
(document/Phases/phase-3-portal-and-embed.md §3, §4: `GET /voices?provider=`).

A DB table would be overkill for a handful of hardcoded entries with no
per-tenant variation. Only lists entries actually verified elsewhere in this
repo — no invented speaker names: `sarvam`'s `anushka` is the one used in
`scripts/seed.py`/`tests/conftest.py`; `indic_tts`'s `hi_IN-pratham-medium`
is the one Piper model actually run in `AI/services/indic-tts` (see
HANDOVER.md). `whisper` is STT-only, so it has no voices.

`preview_url` is `null` for every entry — no sample audio is bundled and no
live TTS call is wired up to generate one this phase.
"""

from __future__ import annotations

from .schemas import VoiceCatalogEntry

VOICE_CATALOG: dict[str, list[VoiceCatalogEntry]] = {
    "sarvam": [
        VoiceCatalogEntry(id="anushka", label="Anushka (Bulbul v2)", language="hi-IN", gender="female"),
    ],
    "whisper": [],
    "indic_tts": [
        VoiceCatalogEntry(
            id="hi_IN-pratham-medium", label="Pratham (Piper, Hindi)", language="hi-IN", gender="male"
        ),
    ],
}


def get_voices(provider: str | None) -> list[VoiceCatalogEntry]:
    if provider is None:
        return [v for voices in VOICE_CATALOG.values() for v in voices]
    return VOICE_CATALOG.get(provider, [])
