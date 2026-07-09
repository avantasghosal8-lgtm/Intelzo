"""Turn-latency probe (document/Phases/phase-1-core-voice-agent.md §5 task 10).

Measures the three legs of a voice turn against live Sarvam APIs:
  - STT: STT.recognize(buffer) wall-clock time
  - LLM: time to first streamed content chunk (time-to-first-token)
  - TTS: time to first synthesized audio frame

There's no physical microphone available to run this through a real
AgentSession, so this calls the same provider instances build_pipeline()
would hand to the agent directly, bypassing LiveKit's room/audio-track
plumbing. STT is timed against a pre-synthesized sample utterance (the same
technique used to verify the STT leg live in the Milestone A follow-up),
not a real spoken utterance, so treat the STT number as a rough proxy, not
a measurement of real-world VAD/turn-detection + streaming STT latency.

"Combined" approximates user_speech_end -> first_agent_audio by summing the
three legs run sequentially, which is roughly what happens today since nothing
in the current pipeline overlaps STT/LLM/TTS (no preemptive generation wired
into this standalone probe). Compare against the budget in
document/Phases/phase-1-core-voice-agent.md §6: p50 < 1.5s, p95 < 2.5s.

Run: uv run python scripts/latency_probe.py [N_TRIALS]
"""

from __future__ import annotations

import asyncio
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dotenv import load_dotenv
from intelzo_providers.pipeline import build_pipeline
from livekit.agents import llm as llm_base
from livekit.agents.utils import http_context

from agent import _load_runtime_config

load_dotenv(str(Path(__file__).resolve().parent.parent / ".env.local"))

SAMPLE_UTTERANCE = "नमस्ते, मुझे क्लिनिक की जानकारी चाहिए।"
SAMPLE_USER_QUESTION = "What are your clinic hours?"
SAMPLE_REPLY_TEXT = "हमारी क्लिनिक सुबह नौ बजे से शाम छह बजे तक खुली रहती है।"


async def _time_stt(stt: object, frames: list) -> float:
    t0 = time.perf_counter()
    await stt.recognize(frames)  # type: ignore[attr-defined]
    return time.perf_counter() - t0


async def _time_llm_first_token(llm_instance: llm_base.LLM, chat_ctx: llm_base.ChatContext) -> float:
    t0 = time.perf_counter()
    async with llm_instance.chat(chat_ctx=chat_ctx) as stream:
        async for chunk in stream:
            if chunk.delta and chunk.delta.content:
                return time.perf_counter() - t0
    return time.perf_counter() - t0


async def _time_tts_first_audio(tts_instance: object, text: str) -> float:
    t0 = time.perf_counter()
    async for _ in tts_instance.synthesize(text):  # type: ignore[attr-defined]
        return time.perf_counter() - t0
    return time.perf_counter() - t0


def _summarize(name: str, times: list[float]) -> None:
    print(
        f"{name:32s} mean={statistics.mean(times):.3f}s  "
        f"p50={statistics.median(times):.3f}s  "
        f"min={min(times):.3f}s  max={max(times):.3f}s"
    )


async def main(n_trials: int) -> None:
    cfg = await _load_runtime_config()
    print(f"provider combo: stt={cfg.stt.provider} llm={cfg.llm.provider} tts={cfg.tts.provider}")
    print(f"trials: {n_trials}\n")

    async with http_context.open():
        stt, llm_instance, tts = build_pipeline(cfg)

        # One-time: synthesize a sample utterance to feed into STT timing below.
        sample_frames = [ev.frame async for ev in tts.synthesize(SAMPLE_UTTERANCE)]

        stt_times: list[float] = []
        llm_times: list[float] = []
        tts_times: list[float] = []

        for i in range(n_trials):
            stt_times.append(await _time_stt(stt, sample_frames))

            chat_ctx = llm_base.ChatContext.empty()
            chat_ctx.add_message(role="system", content=cfg.flow.system_prompt)
            chat_ctx.add_message(role="user", content=SAMPLE_USER_QUESTION)
            llm_times.append(await _time_llm_first_token(llm_instance, chat_ctx))

            tts_times.append(await _time_tts_first_audio(tts, SAMPLE_REPLY_TEXT))
            print(f"  trial {i + 1}/{n_trials} done")

        print()
        _summarize("STT recognize()", stt_times)
        _summarize("LLM time-to-first-token", llm_times)
        _summarize("TTS time-to-first-audio", tts_times)

        combined = [
            s + m + t for s, m, t in zip(stt_times, llm_times, tts_times, strict=True)
        ]
        _summarize("Combined (approx. turn latency)", combined)

        p50 = statistics.median(combined)
        p95 = (
            statistics.quantiles(combined, n=20)[18]
            if len(combined) >= 5
            else max(combined)
        )
        budget_p50, budget_p95 = 1.5, 2.5
        print(
            f"\nBudget (phase-1 doc §6): p50 < {budget_p50}s, p95 < {budget_p95}s\n"
            f"  p50 = {p50:.3f}s  [{'OK' if p50 < budget_p50 else 'OVER BUDGET'}]\n"
            f"  p95 = {p95:.3f}s  [{'OK' if p95 < budget_p95 else 'OVER BUDGET'}]"
        )


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 8
    asyncio.run(main(n))
