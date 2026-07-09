"""Shared types for connector adapters — split out from `connector_adapters.py`
so it and `db_connector_adapters.py` can both depend on these without a
circular import between the two adapter modules themselves (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §4). Re-exported
from `connector_adapters.py` so every existing `from app.connector_adapters
import RunResult` import keeps working unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class RunResult:
    ok: bool
    response_summary: dict[str, Any]
    error: str | None = None


class ConnectorAdapter(Protocol):
    async def send(
        self, config: dict[str, Any], credentials: dict[str, Any], payload: dict[str, Any], *,
        operation: str | None = None,
    ) -> RunResult: ...
