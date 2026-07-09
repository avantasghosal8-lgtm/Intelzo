"""Deterministic `LLMClient` stand-in for tests — no network calls. Shared
by this package's own engine tests and by Backend/api's test suite for the
`/call-flows/{id}/simulate` endpoint, so both exercise identical scripting
behavior."""

from __future__ import annotations

from typing import Any, Callable


class FakeLLM:
    def __init__(
        self,
        responses: list[str] | None = None,
        responder: Callable[[str, list[dict[str, str]]], str] | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: list[dict[str, object]] = []

    async def complete(self, *, system: str, messages: list[dict[str, str]]) -> str:
        self.calls.append({"system": system, "messages": messages})
        if self._responder is not None:
            return self._responder(system, messages)
        if not self._responses:
            raise AssertionError("FakeLLM ran out of scripted responses")
        return self._responses.pop(0)


class FakeKnowledgeSearcher:
    """Phase 7 — deterministic `KnowledgeSearcher` stand-in. `results`
    defaults to "always found" (a fixed snippet list); pass `[]` to
    exercise the not-found/fallback path, or raise via `error` to exercise
    the timeout/error path (both fold to the same behavior in the engine)."""

    def __init__(self, results: list[str] | None = None, *, error: Exception | None = None) -> None:
        self._results = [] if results is None else list(results)
        self._error = error
        self.calls: list[dict[str, object]] = []

    async def search(self, *, collections: list[str], query: str) -> list[str]:
        self.calls.append({"collections": collections, "query": query})
        if self._error is not None:
            raise self._error
        return list(self._results)


class FakeLookupExecutor:
    """Phase 7 — deterministic `LookupExecutor` stand-in. `response`
    defaults to `{}` (call succeeds, nothing matched by `response_mapping`);
    pass `error` to exercise the `on_error` path."""

    def __init__(self, response: dict[str, Any] | None = None, *, error: Exception | None = None) -> None:
        self._response = {} if response is None else dict(response)
        self._error = error
        self.calls: list[dict[str, object]] = []

    async def call(
        self, *, connector_id: str, operation: str = "default", request: dict[str, Any], timeout_seconds: float
    ) -> dict[str, Any]:
        self.calls.append(
            {"connector_id": connector_id, "operation": operation, "request": request, "timeout_seconds": timeout_seconds}
        )
        if self._error is not None:
            raise self._error
        return dict(self._response)


class FakeActionDispatcher:
    """Phase 7 — deterministic `ActionDispatcher` stand-in. Records every
    dispatch call for assertions; pass `error` to exercise the
    fire-and-forget failure path (the engine logs it to the trace and
    continues regardless)."""

    def __init__(self, *, error: Exception | None = None) -> None:
        self._error = error
        self.calls: list[dict[str, object]] = []

    async def dispatch(self, *, connector_id: str, payload: dict[str, Any]) -> None:
        self.calls.append({"connector_id": connector_id, "payload": payload})
        if self._error is not None:
            raise self._error
