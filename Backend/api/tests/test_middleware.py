from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_security_headers_present(client):
    resp = await client.get("/healthz")
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["x-frame-options"] == "DENY"
    assert resp.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "strict-transport-security" in resp.headers


async def test_request_id_echoed_and_generated(client):
    resp = await client.get("/healthz")
    assert resp.headers["x-request-id"]

    resp2 = await client.get("/healthz", headers={"X-Request-Id": "test-request-id-123"})
    assert resp2.headers["x-request-id"] == "test-request-id-123"


async def test_metrics_endpoint_serves_prometheus_text(client):
    resp = await client.get("/metrics")
    assert resp.status_code == 200
    assert "text/plain" in resp.headers["content-type"]
