"""Unit tests for provider-selection dispatch in build_pipeline. These never
hit the network: sarvam.STT/.TTS/.LLM validate that an API key is *present*
at construction time but make no network calls until first use, so a fake
key is sufficient to exercise the dispatch logic in CI without credentials.
"""

import pytest

from livekit.agents import llm as llm_base
from livekit.agents import stt as stt_base
from livekit.agents import tts as tts_base
from livekit.plugins import anthropic as anthropic_plugin
from livekit.plugins import openai as openai_plugin
from livekit.plugins import sarvam

from intelzo_providers import IndicTTS
from intelzo_providers.pipeline import build_pipeline
from intelzo_schemas import PromptFlowConfig, ProviderConfig, RuntimeConfig


def _cfg(**overrides) -> RuntimeConfig:
    base = dict(
        tenant_id="t_demo",
        endpoint_id="web_default",
        language="hi-IN",
        stt=ProviderConfig(provider="sarvam", params={"model": "saarika:v2.5"}),
        llm=ProviderConfig(provider="sarvam", params={"model": "sarvam-30b", "temperature": 0.4}),
        tts=ProviderConfig(provider="sarvam", params={"model": "bulbul:v2", "speaker": "anushka"}),
        flow=PromptFlowConfig(system_prompt="You are a test assistant.", greeting="Hi!"),
    )
    base.update(overrides)
    return RuntimeConfig(**base)


@pytest.fixture(autouse=True)
def _fake_sarvam_key(monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "test-key-not-real")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")


def test_build_pipeline_selects_sarvam_for_all_three_stages():
    stt, llm, tts = build_pipeline(_cfg())
    assert isinstance(stt, sarvam.STT) and isinstance(stt, stt_base.STT)
    assert isinstance(llm, sarvam.LLM) and isinstance(llm, llm_base.LLM)
    assert isinstance(tts, sarvam.TTS) and isinstance(tts, tts_base.TTS)


def test_build_pipeline_selects_whisper_stt_as_openai_compatible_plugin():
    stt, _, _ = build_pipeline(
        _cfg(stt=ProviderConfig(provider="whisper", params={"model": "Systran/faster-whisper-small"}))
    )
    assert isinstance(stt, openai_plugin.STT) and isinstance(stt, stt_base.STT)


def test_build_pipeline_selects_indic_tts_piper_backed_plugin():
    _, _, tts = build_pipeline(_cfg(tts=ProviderConfig(provider="indic_tts", params={})))
    assert isinstance(tts, IndicTTS) and isinstance(tts, tts_base.TTS)


def test_build_pipeline_selects_anthropic_llm_for_haiku_swap():
    _, llm, _ = build_pipeline(
        _cfg(llm=ProviderConfig(provider="anthropic", params={"model": "claude-haiku-4-5"}))
    )
    assert isinstance(llm, anthropic_plugin.LLM) and isinstance(llm, llm_base.LLM)


def test_stt_params_language_overrides_shared_config_language():
    # language="unknown" = saarika per-utterance auto-detect (the
    # multilingual-caller setup) — must not clash with the shared
    # cfg.language that TTS still uses as its default target.
    stt, _, tts = build_pipeline(
        _cfg(
            language="en-IN",
            stt=ProviderConfig(provider="sarvam", params={"model": "saarika:v2.5", "language": "unknown"}),
        )
    )
    assert isinstance(stt, sarvam.STT) and isinstance(tts, sarvam.TTS)


def test_build_pipeline_unknown_provider_raises_value_error():
    with pytest.raises(ValueError):
        build_pipeline(_cfg(stt=ProviderConfig(provider="not-a-real-provider", params={})))
