"""Live implementations of `packages/flow-engine`'s three optional seams
(`LLMClient`, `KnowledgeSearcher`, `LookupExecutor`, `ActionDispatcher`) —
Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
§2/§3/§4/§5), the pieces that turn a workflow-type flow's Knowledge/Lookup/
Action nodes from portal-simulator-only stubs into things a live call
actually does.

`SarvamFlowLLM` deliberately mirrors `Backend/api/app/sarvam_llm.py`'s own
choice (a plain `httpx` call against Sarvam's OpenAI-compatible endpoint)
rather than driving `livekit-plugins-sarvam`'s SDK-native `sarvam.LLM`
through its streaming `ChatContext`/`LLMStream` interface — `Engine`'s
`LLMClient` protocol is a one-shot "system + messages in, string out" call
per turn, the wrong shape for that streaming interface, and exactly the
shape Backend/api's own text simulator already solved this same way. The
three Backend* classes all go through `BackendClient` — the agent never
talks to Postgres or decrypts a connector's credentials itself, same
boundary as everything else it already does.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from backend_client import BackendClient

_SARVAM_CHAT_COMPLETIONS_URL = "https://api.sarvam.ai/v1/chat/completions"


class SarvamFlowLLM:
    """Implements `intelzo_flow_engine.LLMClient`. Reads `SARVAM_API_KEY`
    directly from the environment — the same convention `sarvam.STT/LLM/TTS`
    already rely on implicitly in `intelzo_providers.pipeline.build_pipeline`."""

    def __init__(self, *, model: str = "sarvam-30b", temperature: float = 0.4) -> None:
        self._model = model
        self._temperature = temperature

    async def complete(self, *, system: str, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self._model,
            "temperature": self._temperature,
            "messages": [{"role": "system", "content": system}, *messages],
        }
        headers = {"api-subscription-key": os.environ.get("SARVAM_API_KEY", "")}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(_SARVAM_CHAT_COMPLETIONS_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
        return data["choices"][0]["message"]["content"]


class BackendKnowledgeSearcher:
    """Implements `intelzo_flow_engine.KnowledgeSearcher` via
    `POST /internal/kb-search`."""

    def __init__(self, backend: BackendClient) -> None:
        self._backend = backend

    async def search(self, *, collections: list[str], query: str) -> list[str]:
        return await self._backend.kb_search(collections=collections, query=query)


class BackendLookupExecutor:
    """Implements `intelzo_flow_engine.LookupExecutor` via
    `POST /internal/actions/lookup`."""

    def __init__(self, backend: BackendClient, *, call_id: str | None) -> None:
        self._backend = backend
        self._call_id = call_id

    async def call(
        self, *, connector_id: str, operation: str = "default", request: dict[str, Any], timeout_seconds: float
    ) -> dict[str, Any]:
        return await self._backend.actions_lookup(
            connector_id=connector_id, operation=operation, request=request, timeout_seconds=timeout_seconds,
            call_id=self._call_id,
        )


class BackendActionDispatcher:
    """Implements `intelzo_flow_engine.ActionDispatcher` via
    `POST /internal/actions/dispatch`."""

    def __init__(self, backend: BackendClient, *, call_id: str | None) -> None:
        self._backend = backend
        self._call_id = call_id

    async def dispatch(self, *, connector_id: str, payload: dict[str, Any]) -> None:
        await self._backend.actions_dispatch(connector_id=connector_id, payload=payload, call_id=self._call_id)
