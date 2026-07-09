"""Prometheus metrics (Phase 6 §3). `GET /metrics` (app/main.py) exposes
these in the standard text-exposition format for a Prometheus scrape —
see infra/observability/docker-compose.yml for a self-hosted Prometheus +
Grafana stack that scrapes it locally.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "path", "status"],
)

runtime_config_cache_lookups_total = Counter(
    "runtime_config_cache_lookups_total",
    "GET /runtime-config resolutions by cache outcome",
    ["result"],  # hit|miss
)

active_calls = Gauge("active_calls", "Calls currently in progress (started, not yet ended)")

usage_alert_dispatch_total = Counter(
    "usage_alert_dispatch_total",
    "Usage-threshold alert dispatch attempts",
    ["status"],  # sent|failed|no_connector
)

usage_ingest_lag_seconds = Gauge(
    "usage_ingest_lag_seconds",
    "Age of the most recently ingested usage event, measured at ingest time",
)
