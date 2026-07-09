"""SSRF guard for tenant-configured outbound connectors (Phase 8,
document/Phases/phase-8-integration-studio-and-forms.md §3f): a tenant's
`webhook`/`api_lookup`/`database` connector config carries a URL or host the
*backend process itself* dials out to — the classic SSRF vector (a
malicious tenant pointing a connector at cloud metadata, or at this
deployment's own internal services, to read/probe things they have no
business reaching).

Link-local/multicast/unspecified/reserved ranges (169.254.0.0/16 — cloud
metadata included — and friends) are always blocked, no override: nothing
resolvable there is ever a legitimate tenant integration target. Loopback
and RFC1918 private ranges are blocked *by default* but overridable via
`settings.egress_guard_allow_private_network`: many real SMB integrations
(an on-prem PMS, a VPC-peered database) legitimately live on a private
network the operator has deliberately connected this deployment to, and a
single-box self-hosted deployment may legitimately run a tenant's database
on the very same host as this backend — so treating loopback/private IPs
as always-forbidden would break the core use case Phase 8 is built for
(see the phase doc's §3f/§4c, and `scripts/seed.py`'s own demo database
connector, which deliberately points at this environment's dev Postgres).

A hostname that fails to resolve at all (including this project's own test
suite's `*.example.test` domains — RFC 2606 reserved, never resolvable) is
treated as *allowed*, not blocked: there's no real address being reached to
protect against, and the actual connection attempt will fail on its own
right after. Blocking only ever applies to a hostname/IP that resolves to
something concrete.

Known limitation, not solved this pass: this resolves the host once, here,
ahead of the actual connection — a DNS-rebinding attacker could change what
the hostname resolves to between this check and httpx's/the DB driver's own
connection. Full protection would mean pinning the resolved IP into the
actual TCP connection (e.g. a custom httpx transport), which is real
additional engineering deferred to a future pass.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

from .settings import settings


class EgressBlockedError(ValueError):
    pass


async def assert_host_allowed(host: str) -> None:
    if not host:
        raise EgressBlockedError("no host given")

    loop = asyncio.get_running_loop()
    try:
        addrinfo = await loop.getaddrinfo(host, None)
    except socket.gaierror:
        return  # unresolvable — nothing to block, see module docstring

    for family, _, _, _, sockaddr in addrinfo:
        ip = ipaddress.ip_address(sockaddr[0])
        # Order matters: Python's ipaddress module classifies link-local
        # addresses (cloud metadata included) as ALSO `is_private`, and IPv6
        # loopback (`::1`) as ALSO `is_reserved` — so the always-blocked
        # checks must run first and explicitly exempt loopback, or those two
        # quirks would either let metadata through the override or hard-block
        # loopback with no override, both wrong.
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            raise EgressBlockedError(
                f"host '{host}' resolves to a disallowed address ({ip}) — link-local/metadata "
                "ranges are always blocked, no override"
            )
        if ip.is_reserved and not ip.is_loopback:
            raise EgressBlockedError(
                f"host '{host}' resolves to a reserved address ({ip}), always blocked, no override"
            )
        if ip.is_loopback or ip.is_private:
            if not settings.egress_guard_allow_private_network:
                raise EgressBlockedError(
                    f"host '{host}' resolves to a loopback/private-network address ({ip}), blocked "
                    "by default — set EGRESS_GUARD_ALLOW_PRIVATE_NETWORK=true to allow tenant "
                    "connectors to reach private infra (e.g. a VPC-peered database, or a single-box "
                    "deployment's own DB)"
                )


async def assert_url_allowed(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise EgressBlockedError(f"unsupported scheme '{parsed.scheme}' — only http/https are allowed")
    if not parsed.hostname:
        raise EgressBlockedError("URL has no host")
    await assert_host_allowed(parsed.hostname)
