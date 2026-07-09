"""OpenTelemetry tracing setup for Backend/api (Phase 6 §3). Same no-op-by-
default gating as every other optional-infra feature in this codebase
(`livekit_*`/`object_storage_*` in settings.py): OpenTelemetry's default
global TracerProvider is already a real no-op, so `configure_tracing()` only
installs a real exporter when `OTEL_EXPORTER_OTLP_ENDPOINT` is set — nothing
else in the app needs an "if configured" check of its own.

FastAPI is auto-instrumented (app/main.py's `FastAPIInstrumentor.instrument_app`)
so every request gets a root span for free; `routers/runtime_config.py` adds
one manual child span around cache-hit vs. DB-resolve, since that's the one
specific thing Phase 6 §3's span tree calls out by name for this service.
"""

from __future__ import annotations

import os

from opentelemetry import trace

_configured = False


def configure_tracing(service_name: str) -> None:
    global _configured
    if _configured:
        return
    _configured = True

    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if not endpoint:
        return

    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("intelzo")
