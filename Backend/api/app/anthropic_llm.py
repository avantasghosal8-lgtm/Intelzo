"""Standalone Anthropic Messages-API client for the Flow Studio text
simulator — the Claude counterpart of `sarvam_llm.SarvamLLM`, used when a
tenant's voice config selects `llm_provider="anthropic"` so the simulator
runs the same LLM a live call would (the simulator's whole promise is that
a portal preview matches caller behavior).

Same deliberate plain-`httpx` choice as `sarvam_llm.py`: one-shot
"system + messages in, string out" is the wrong shape for the streaming
SDK, and this API service shouldn't grow an `anthropic` dependency for a
single POST.
"""

from __future__ import annotations

import httpx

from .settings import settings

_ANTHROPIC_MESSAGES_URL = "https://api.anthropic.com/v1/messages"
_ANTHROPIC_VERSION = "2023-06-01"


def _shape_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Claude's Messages API requires the list to start with a user turn, and
    treats a *trailing* assistant turn as a prefill to continue — when the
    model judges that text already complete, it validly returns an empty
    completion (bit the live agent 2026-07-12; the flow engine's opening
    line runs with history == [assistant greeting]). Bracket assistant-edged
    histories with neutral user turns so the model is always asked for a
    fresh reply. Mirrors `AI/agent/src/workflow_adapters.py`."""
    shaped = list(messages)
    if not shaped or shaped[0].get("role") != "user":
        shaped.insert(0, {"role": "user", "content": "(The caller has just connected.)"})
    if shaped[-1].get("role") == "assistant":
        shaped.append({"role": "user", "content": "(The caller is listening — say your next line.)"})
    return shaped


class AnthropicLLM:
    """Implements `intelzo_flow_engine.LLMClient`'s `complete()` protocol."""

    def __init__(self, *, model: str = "claude-haiku-4-5", temperature: float = 0.4) -> None:
        self._model = model
        self._temperature = temperature

    async def complete(self, *, system: str, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self._model,
            "max_tokens": 1024,
            "temperature": self._temperature,
            "system": system,
            "messages": _shape_messages(messages),
        }
        headers = {"x-api-key": settings.anthropic_api_key, "anthropic-version": _ANTHROPIC_VERSION}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_ANTHROPIC_MESSAGES_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        content = "".join(block.get("text", "") for block in data.get("content", []))
        if not content:
            raise RuntimeError("Anthropic returned an empty completion")
        return content
