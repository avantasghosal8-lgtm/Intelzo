"""Standalone Sarvam chat-completion client for the Flow Studio text
simulator (document/Phases/phase-3.2-flow-studio.md §3).

Deliberately a plain `httpx` call against Sarvam's OpenAI-compatible
endpoint rather than a dependency on `livekit-plugins-sarvam` — that plugin
is built around livekit-agents' `ChatContext` object model for use inside a
live `AgentSession`, which is the wrong shape for a one-shot "system prompt +
message list in, string out" call from a plain FastAPI request handler, and
pulling in the full livekit-agents dependency tree into this API service
just for one HTTP call isn't worth it.
"""

from __future__ import annotations

import httpx

from .settings import settings

_SARVAM_CHAT_COMPLETIONS_URL = "https://api.sarvam.ai/v1/chat/completions"


class SarvamLLM:
    """Implements `intelzo_flow_engine.LLMClient`'s `complete()` protocol."""

    def __init__(self, *, model: str = "sarvam-30b", temperature: float = 0.4) -> None:
        self._model = model
        self._temperature = temperature

    async def complete(self, *, system: str, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        headers = {"api-subscription-key": settings.sarvam_api_key}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_SARVAM_CHAT_COMPLETIONS_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        content = data["choices"][0]["message"]["content"]
        if not content:
            # sarvam-30b can burn its whole token budget on reasoning_content
            # and return content=null with HTTP 200 (finish_reason="length") —
            # surface it as a clean failure instead of letting a None reach
            # callers that expect str (observed live 2026-07-12: the flow
            # simulator 500'd on `raw.strip()`).
            raise RuntimeError("Sarvam returned an empty completion (reasoning consumed the token budget)")
        return content
