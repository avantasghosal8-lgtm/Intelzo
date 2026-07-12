"""build_pipeline(cfg) -> (stt, llm, tts): livekit-agents SDK-native provider
instances, ready to pass directly into AgentSession(stt=..., tts=...) / an
Agent's llm=... kwarg.

Deliberate deviation from the original hand-rolled `Protocol`-based
STTProvider/TTSProvider/LLMProvider sketch in
document/Phases/phase-1-core-voice-agent.md §4: that design predates the
discovery that an official, actively-maintained `livekit-plugins-sarvam`
package (and the SDK's own stt.STT/tts.TTS/llm.LLM base classes) already
exist. Returning actual SDK instances here means everything drops straight
into AgentSession idiomatically, instead of adapting through a parallel
interface the SDK doesn't know about.

whisper STT: the repo phase-1-core-voice-agent.md §3 named
(etalab-ia/faster-whisper-server) no longer exists — it was an unmodified
fork of fedirz/faster-whisper-server, since renamed/broadened into
speaches-ai/speaches. We run the still-published `fedirz/faster-whisper-server`
Docker image (verified working, see AI/services/whisper/README.md), which
exposes an OpenAI-compatible POST /v1/audio/transcriptions — so instead of a
bespoke WhisperSTT class we just point livekit-plugins-openai's STT at it via
base_url, same idea as the Sarvam LLM being an OpenAI-compatible wrapper.

indic_tts TTS: also deviates from phase-1-core-voice-agent.md §3 — the named
AI4Bharat/Indic-TTS repo is frozen 2022-era research code with no ready
inference wrapper (see AI/services/indic-tts/README.md for the full
evaluation). Using Piper TTS instead (self-hosted, AI/services/indic-tts) —
verified fast and good quality on CPU for Hindi. See indic_tts.py for the
IndicTTS plugin class (Piper's own HTTP server needed a thin ChunkedStream
adapter, unlike whisper which was directly OpenAI-compatible).
"""

from __future__ import annotations

import os

from livekit.agents import llm as llm_base
from livekit.agents import stt as stt_base
from livekit.agents import tts as tts_base
from livekit.plugins import anthropic as anthropic_plugin
from livekit.plugins import openai as openai_plugin
from livekit.plugins import sarvam

from intelzo_schemas import RuntimeConfig

from .indic_tts import IndicTTS
from .tts_cache import maybe_wrap_with_cache

# Infra-level (not tenant-level) config: where the self-hosted whisper
# service lives. Analogous to SARVAM_API_KEY being read from the
# environment rather than RuntimeConfig — "which cluster/host" isn't a
# per-tenant decision.
_WHISPER_SERVICE_URL = os.environ.get("WHISPER_SERVICE_URL", "http://localhost:8001")


def _whisper_language_code(language: str) -> str:
    # RuntimeConfig.language is BCP-47 (e.g. "hi-IN"); the OpenAI-compatible
    # transcription API (and faster-whisper-server) expects a bare
    # ISO-639-1 code (e.g. "hi").
    return language.split("-")[0]


def build_pipeline(cfg: RuntimeConfig) -> tuple[stt_base.STT, llm_base.LLM, tts_base.TTS]:
    tts = maybe_wrap_with_cache(
        _build_tts(cfg), provider=cfg.tts.provider, language=cfg.language, params=cfg.tts.params
    )
    return _build_stt(cfg), _build_llm(cfg), tts


def _build_stt(cfg: RuntimeConfig) -> stt_base.STT:
    provider = cfg.stt.provider
    if provider == "sarvam":
        # params may override the shared cfg.language — e.g. language
        # "unknown" turns on saarika's per-utterance auto-detect so one
        # endpoint understands English/Hindi/Tamil callers alike, while
        # cfg.language keeps meaning "the call's default/greeting language"
        # for TTS and whisper.
        params = dict(cfg.stt.params)
        language = params.pop("language", cfg.language)
        return sarvam.STT(language=language, **params)
    if provider == "whisper":
        return openai_plugin.STT(
            base_url=f"{_WHISPER_SERVICE_URL}/v1",
            api_key="not-needed",
            language=_whisper_language_code(cfg.language),
            **cfg.stt.params,
        )
    raise ValueError(f"Unknown STT provider: {provider!r}")


def _build_llm(cfg: RuntimeConfig) -> llm_base.LLM:
    provider = cfg.llm.provider
    if provider == "sarvam":
        return sarvam.LLM(**cfg.llm.params)
    if provider == "anthropic":
        # Swaps only the LLM leg — STT/TTS stay on whatever the tenant's
        # ProviderConfig already names (Sarvam by default). Reads
        # ANTHROPIC_API_KEY from the environment, same convention as
        # SARVAM_API_KEY for the sarvam.* plugins.
        return anthropic_plugin.LLM(**cfg.llm.params)
    raise ValueError(f"Unknown LLM provider: {provider!r}")


def _build_tts(cfg: RuntimeConfig) -> tts_base.TTS:
    provider = cfg.tts.provider
    if provider == "sarvam":
        # Same override seam as _build_stt — and the agent may further
        # retarget this at runtime via tts.update_options() when a caller
        # switches language mid-call (bulbul v2 speakers are multilingual).
        params = dict(cfg.tts.params)
        target = params.pop("target_language_code", cfg.language)
        return sarvam.TTS(target_language_code=target, **params)
    if provider == "indic_tts":
        return IndicTTS(**cfg.tts.params)
    raise ValueError(f"Unknown TTS provider: {provider!r}")
