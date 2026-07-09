"""Unit tests for app/egress_guard.py's SSRF guard (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §3f)."""

from __future__ import annotations

import pytest

from app import egress_guard
from app.egress_guard import EgressBlockedError, assert_host_allowed, assert_url_allowed
from app.settings import settings

pytestmark = pytest.mark.asyncio


async def test_allows_public_looking_host_that_fails_to_resolve():
    # RFC 2606 reserved — never resolves anywhere, matches this repo's own
    # connector-adapter test fixtures (pms.example.test etc.). Nothing to
    # block since nothing real is being reached.
    await assert_host_allowed("api.example.test")


async def test_blocks_loopback_ipv4_by_default(monkeypatch):
    # Forced to False rather than asserted, so this test is deterministic
    # regardless of a developer's own local .env.local override (e.g. this
    # project's own dev box sets EGRESS_GUARD_ALLOW_PRIVATE_NETWORK=true to
    # test scripts/seed.py's demo database connector against localhost).
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    with pytest.raises(EgressBlockedError, match="loopback/private-network"):
        await assert_host_allowed("127.0.0.1")


async def test_blocks_loopback_hostname_by_default(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    with pytest.raises(EgressBlockedError, match="loopback/private-network"):
        await assert_host_allowed("localhost")


async def test_allows_loopback_when_override_enabled(monkeypatch):
    """A single-box self-hosted deployment may legitimately run a tenant's
    own database on the same host as this backend (see
    `scripts/seed.py`'s demo database connector)."""
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    await assert_host_allowed("127.0.0.1")
    await assert_host_allowed("localhost")


async def test_blocks_cloud_metadata_link_local_address_even_with_override(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    with pytest.raises(EgressBlockedError, match="no override"):
        await assert_host_allowed("169.254.169.254")


async def test_blocks_private_network_by_default(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    with pytest.raises(EgressBlockedError, match="loopback/private-network"):
        await assert_host_allowed("10.0.0.5")


async def test_allows_private_network_when_override_enabled(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", True)
    await assert_host_allowed("10.0.0.5")
    await assert_host_allowed("192.168.1.10")


async def test_allows_public_ip():
    await assert_host_allowed("8.8.8.8")


async def test_url_helper_rejects_non_http_scheme():
    with pytest.raises(EgressBlockedError, match="scheme"):
        await assert_url_allowed("ftp://example.test/x")


async def test_url_helper_extracts_host_and_checks_it(monkeypatch):
    monkeypatch.setattr(settings, "egress_guard_allow_private_network", False)
    with pytest.raises(EgressBlockedError, match="loopback/private-network"):
        await assert_url_allowed("https://127.0.0.1:8000/internal")


async def test_url_helper_allows_normal_public_url():
    await assert_url_allowed("https://api.example.test/v1/rooms")
