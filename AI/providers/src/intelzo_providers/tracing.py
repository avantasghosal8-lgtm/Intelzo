"""OpenTelemetry tracing (Phase 6, document/Phases/phase-6-observability-security-and-scale.md
§3): one span per call, one child span per stt/llm/tts turn — directly
produces the per-provider latency breakdown the still-open Sarvam
time-to-first-token investigation (HANDOVER.md §4) needs.

Spans are built from livekit-agents' own `*Metrics` events (`timestamp` =
completion time, `duration`/`ttft`/`ttfb` already measured by the SDK)
rather than wrapping every stt/llm/tts call directly — `AgentSession` is
what actually invokes those, not agent.py's own code, so reconstructing a
span after the fact from metrics it already emits is the non-invasive way
to get this without instrumenting livekit-agents internals.

No-op with zero configuration, same gating philosophy as every
infra-optional feature in this codebase (`livekit_*`/`object_storage_*` in
Backend/api/app/settings.py): OpenTelemetry's default global TracerProvider
is a real no-op until something calls `trace.set_tracer_provider(...)` —
`configure_tracing()` only does that when `OTEL_EXPORTER_OTLP_ENDPOINT` is
set, so call sites never need an "if configured" check of their own.
"""

from __future__ import annotations

import os

from opentelemetry import trace
from opentelemetry.trace import Span

_configured = False


def configure_tracing(service_name: str) -> None:
    global _configured
    if _configured:
        return
    _configured = True

    endpoint = os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT", "")
    if not endpoint:
        return  # global tracer stays the OTel API's built-in no-op

    from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import SERVICE_NAME, Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({SERVICE_NAME: service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint, insecure=True)))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("intelzo")


def start_call_span(*, tenant_id: str, endpoint_id: str) -> Span:
    return tracer.start_span("call", attributes={"tenant_id": tenant_id, "endpoint_id": endpoint_id})


def end_call_span(span: Span) -> None:
    span.end()


def record_stage_span(
    stage: str,
    *,
    provider: str,
    duration: float,
    start_time_unix: float,
    parent: Span,
    extra: dict[str, float] | None = None,
) -> None:
    """One completed span for a single stt/llm/tts request. `start_time_unix`
    is the Metrics event's own `timestamp` (completion time) — `duration`
    (0.0 for streaming STT, per livekit-agents' own docstring) is subtracted
    to reconstruct when the request actually started."""
    attributes: dict[str, float | str] = {"provider": provider, "duration_s": duration}
    if extra:
        attributes.update(extra)
    start_ns = int((start_time_unix - max(duration, 0.0)) * 1_000_000_000)
    end_ns = int(start_time_unix * 1_000_000_000)
    span = tracer.start_span(
        stage, context=trace.set_span_in_context(parent), start_time=start_ns, attributes=attributes
    )
    span.end(end_time=end_ns)
