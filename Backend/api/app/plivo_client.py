"""Plivo outbound Call API client (document/Phases/phase-4-telephony-and-sip.md
§2/§7) — the one place Backend/api talks to Plivo's REST API directly. The
answer_url it passes is served by `AI/services/telephony-gateway`, not this
backend (the gateway owns all Plivo-facing HTTP/WS surface for the inbound
media path — see the phase-4 doc's architecture diagram); this client only
ever *initiates* a call.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx


@dataclass
class PlivoCallResult:
    ok: bool
    request_uuid: str | None
    error: str | None


async def start_recording(*, auth_id: str, auth_token: str, call_uuid: str) -> str | None:
    """Plivo's record-an-ongoing-call API — returns the Plivo-hosted
    recording URL (the response carries it synchronously), or None on any
    failure. Fail-soft by design: a recording problem must never affect the
    call itself."""
    url = f"https://api.plivo.com/v1/Account/{auth_id}/Call/{call_uuid}/Record/"
    try:
        async with httpx.AsyncClient(timeout=10.0, auth=(auth_id, auth_token)) as client:
            resp = await client.post(url, json={"file_format": "mp3"})
        if 200 <= resp.status_code < 300:
            return resp.json().get("url")
    except httpx.HTTPError:
        pass
    return None


async def place_call(
    *,
    auth_id: str,
    auth_token: str,
    from_number: str,
    to_number: str,
    answer_url: str,
) -> PlivoCallResult:
    url = f"https://api.plivo.com/v1/Account/{auth_id}/Call/"
    body = {
        "from": from_number,
        "to": to_number,
        "answer_url": answer_url,
        "answer_method": "POST",
    }
    try:
        async with httpx.AsyncClient(timeout=10.0, auth=(auth_id, auth_token)) as client:
            resp = await client.post(url, json=body)
        if 200 <= resp.status_code < 300:
            data = resp.json()
            return PlivoCallResult(ok=True, request_uuid=data.get("request_uuid"), error=None)
        return PlivoCallResult(ok=False, request_uuid=None, error=f"HTTP {resp.status_code}: {resp.text[:500]}")
    except httpx.HTTPError as exc:
        return PlivoCallResult(ok=False, request_uuid=None, error=str(exc))
