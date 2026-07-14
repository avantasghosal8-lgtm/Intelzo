"""Structured JSON logging (Phase 6, document/Phases/phase-6-observability-security-and-scale.md
§3: "every log line... carries tenant_id and call_id"). Backend/api had no
logging setup before this — AI/agent's `ctx.log_context_fields` is a separate,
LiveKit-native mechanism this doesn't share (see that package's agent.py).

`request_id`/`tenant_id`/`call_id` are bound per-request by
app/middleware.py::RequestContextMiddleware via contextvars, then read here
by the formatter — no logger call site has to pass them explicitly.

PII rule (doc §3: "transcript text never logged at info level"): call this
module's `scrub_pii()` on anything that might contain call/transcript
content before logging it. There's no way to enforce this at the type level
in Python; it's a convention, same as the credentials-never-in-audit-metadata
rule in app/audit.py.
"""

from __future__ import annotations

import json
import logging
import os
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
tenant_id_var: ContextVar[str | None] = ContextVar("tenant_id", default=None)
call_id_var: ContextVar[str | None] = ContextVar("call_id", default=None)

_REDACTED = "***redacted***"
# Field names that must never appear verbatim in a log line — matches the
# kinds of values app/audit.py's docstring calls out as off-limits for
# metadata (transcript/call content, credentials).
_SENSITIVE_KEYS = {"transcript", "message_text", "text", "credentials", "password", "secret", "access_token"}


def scrub_pii(fields: dict[str, Any]) -> dict[str, Any]:
    """Best-effort redaction for ad-hoc structured `extra=` dicts passed to a
    logger call — replaces any key that looks like it might hold call
    content or a credential. Not a substitute for just not logging that data
    in the first place."""
    return {k: (_REDACTED if k.lower() in _SENSITIVE_KEYS else v) for k, v in fields.items()}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request_id = request_id_var.get()
        tenant_id = tenant_id_var.get()
        call_id = call_id_var.get()
        if request_id:
            payload["request_id"] = request_id
        if tenant_id:
            payload["tenant_id"] = tenant_id
        if call_id:
            payload["call_id"] = call_id
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        # Anything passed via logging's `extra=` ends up as a plain attribute
        # on the record — only forward the ones this app actually adds.
        extra = getattr(record, "fields", None)
        if extra:
            payload.update(scrub_pii(extra))
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handlers: list[logging.Handler] = [handler]
    # Durable, date-rotated local file (set INTELZO_LOG_DIR to enable) — the
    # console stream is truncated on every dev restart; this keeps the same
    # JSON lines (tenant_id/call_id correlation included) across restarts,
    # one file per day, 14 days kept. Same env convention as AI/agent and
    # the telephony gateway.
    log_dir = os.environ.get("INTELZO_LOG_DIR", "")
    if log_dir:
        from logging.handlers import TimedRotatingFileHandler
        from pathlib import Path

        Path(log_dir).mkdir(parents=True, exist_ok=True)
        file_handler = TimedRotatingFileHandler(
            Path(log_dir) / "backend-api.log", when="midnight", backupCount=14, encoding="utf-8"
        )
        file_handler.setFormatter(JsonFormatter())
        handlers.append(file_handler)
    root = logging.getLogger()
    root.handlers = handlers
    root.setLevel(level)
    # uvicorn's own loggers otherwise attach their own default formatter/handler
    # (double-logs, plain text) — route them through the same JSON handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uv_logger = logging.getLogger(name)
        uv_logger.handlers = handlers
        uv_logger.propagate = False
