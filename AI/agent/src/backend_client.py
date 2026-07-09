"""Thin HTTP client for Backend/api's internal API
(document/Phases/phase-2-multitenant-backend.md §4, §5) — call lifecycle and
usage-event reporting from the agent side. Only instantiated when
BACKEND_URL is set (agent.py's existing local-fallback pattern); usage
recording and call-lifecycle rows are a no-op in that offline mode. Phase 7
(document/Phases/phase-7-live-workflow-execution-and-actions.md) added the
three in-call tool methods (`kb_search`/`actions_lookup`/`actions_dispatch`)
and `end_call`'s optional captured-variables reporting.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger("agent.backend_client")


class BackendClient:
    def __init__(self, *, base_url: str, service_token: str, tenant_id: str) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url, headers={"X-Service-Token": service_token}, timeout=10.0
        )
        self._tenant_id = tenant_id

    async def start_call(
        self,
        *,
        endpoint_id: str,
        direction: str,
        room: str | None = None,
        caller_id: str | None = None,
        callee_id: str | None = None,
    ) -> str:
        resp = await self._client.post(
            "/internal/calls",
            json={
                "tenant_id": self._tenant_id,
                "endpoint_id": endpoint_id,
                "direction": direction,
                "livekit_room": room,
                "caller_id": caller_id,
                "callee_id": callee_id,
            },
        )
        resp.raise_for_status()
        return resp.json()["call_id"]

    async def mark_answered(self, call_id: str, *, answered_at: str) -> None:
        # Backend/api only computes calls.duration_seconds when both
        # answered_at AND ended_at are set (app/routers/internal.py) —
        # without this, every call would silently have a null duration.
        # For web/embed calls there's no real ringing period, so "answered"
        # is effectively "the agent session started successfully".
        resp = await self._client.patch(
            f"/internal/calls/{call_id}",
            json={"tenant_id": self._tenant_id, "answered_at": answered_at, "status": "active"},
        )
        resp.raise_for_status()

    async def end_call(
        self,
        call_id: str,
        *,
        status: str,
        ended_at: str,
        captured_variables: dict[str, Any] | None = None,
        call_flow_id: str | None = None,
    ) -> None:
        payload: dict[str, Any] = {"tenant_id": self._tenant_id, "ended_at": ended_at, "status": status}
        # Phase 7 §6c: only sent for workflow-type flows that actually
        # collected something — omitted entirely (not sent as nulls) for
        # prompt-type calls, which have no captures to report.
        if captured_variables is not None and call_flow_id is not None:
            payload["captured_variables"] = captured_variables
            payload["call_flow_id"] = call_flow_id
        resp = await self._client.patch(f"/internal/calls/{call_id}", json=payload)
        resp.raise_for_status()

    async def send_transcripts(self, call_id: str, items: list[dict]) -> None:
        if not items:
            return
        resp = await self._client.post(
            f"/internal/calls/{call_id}/transcript-batch",
            json={"tenant_id": self._tenant_id, "items": items},
        )
        resp.raise_for_status()

    async def send_usage_event(
        self, call_id: str, *, provider: str, metric: str, quantity: float, occurred_at: str
    ) -> None:
        # Fire-and-forget from the caller's perspective (see agent.py's
        # metrics handler) — errors are logged, not raised, so a transient
        # backend blip never interrupts an in-progress call. Sent
        # individually rather than batched every 5s (phase-2 doc §4) —
        # simplification given per-call event volume is small; revisit if
        # this becomes a real load concern.
        try:
            resp = await self._client.post(
                "/internal/usage-events",
                json={
                    "tenant_id": self._tenant_id,
                    "events": [
                        {
                            "tenant_id": self._tenant_id,
                            "call_id": call_id,
                            "provider": provider,
                            "metric": metric,
                            "quantity": quantity,
                            "occurred_at": occurred_at,
                        }
                    ],
                },
            )
            resp.raise_for_status()
        except httpx.HTTPError:
            logger.exception("failed to report usage event (provider=%s metric=%s)", provider, metric)

    async def kb_search(self, *, collections: list[str], query: str, top_k: int = 5) -> list[str]:
        """Phase 7 §3: the live Knowledge node's real search — raises on any
        HTTP failure so `Engine`'s own broad `except Exception` around the
        `KnowledgeSearcher` call (see `packages/flow-engine`) is the single
        place "search failed" degrades to "nothing found," not here."""
        resp = await self._client.post(
            "/internal/kb-search",
            json={"tenant_id": self._tenant_id, "collections": collections, "query": query, "top_k": top_k},
        )
        resp.raise_for_status()
        return resp.json()["snippets"]

    async def actions_lookup(
        self, *, connector_id: str, operation: str = "default", request: dict[str, Any], timeout_seconds: float,
        call_id: str | None,
    ) -> dict[str, Any]:
        """Phase 7 §4: the live Lookup node's real-time request/response
        call. `timeout_seconds` here is just the HTTP client's own budget —
        the authoritative enforcement is server-side (Backend/api's
        `_dispatch`, wrapped around just the adapter's network call), this
        is a bit of slack on top so a slow *response* to a request Backend/api
        already gave up on doesn't hang the agent's own HTTP call either.
        `operation` (Phase 8, document/Phases/phase-8-integration-studio-and-forms.md
        §3a) selects which named operation/saved query the connector runs."""
        resp = await self._client.post(
            "/internal/actions/lookup",
            json={
                "tenant_id": self._tenant_id,
                "connector_id": connector_id,
                "operation": operation,
                "request": request,
                "timeout_seconds": timeout_seconds,
                "call_id": call_id,
            },
            timeout=timeout_seconds + 2.0,
        )
        resp.raise_for_status()
        body = resp.json()
        if not body["ok"]:
            raise RuntimeError(body.get("error") or "lookup failed")
        return body["response"]

    async def actions_dispatch(self, *, connector_id: str, payload: dict[str, Any], call_id: str | None) -> None:
        """Phase 7 §5: the live Action node's real, fire-and-forget
        dispatch. Raises on HTTP failure — `Engine`'s `ActionDispatcher`
        seam already catches broadly around this call and continues the
        flow regardless (fire-and-forget is the engine's contract, not
        this client's)."""
        resp = await self._client.post(
            "/internal/actions/dispatch",
            json={"tenant_id": self._tenant_id, "connector_id": connector_id, "payload": payload, "call_id": call_id},
        )
        resp.raise_for_status()

    async def aclose(self) -> None:
        await self._client.aclose()
