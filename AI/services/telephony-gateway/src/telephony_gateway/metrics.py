"""Prometheus metrics (Phase 6, document/Phases/phase-6-observability-security-and-scale.md
§3) — same `/metrics` scrape convention as Backend/api's app/metrics.py."""

from __future__ import annotations

from prometheus_client import Gauge

active_streams = Gauge("active_streams", "Plivo audio streams currently bridged to a LiveKit room")
