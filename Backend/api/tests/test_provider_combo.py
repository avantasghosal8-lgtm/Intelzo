"""Phase-2 doc §7 ("two tenants, different providers"): proves
GET /runtime-config resolves a *different* tenant's non-Sarvam provider
choices correctly from the DB — not just that build_pipeline()'s dispatch
logic works in isolation (already covered by
AI/providers/tests/test_pipeline.py). `seeded_tenant` (conftest.py) is
always all-Sarvam, so this builds its own tenant with a whisper+indic_tts
`VoiceConfig` directly, the same way conftest.py's own fixtures do.
"""

from __future__ import annotations

import uuid

import pytest

from app.db import owner_session
from app.models import CallFlow, TelephonyEndpoint, Tenant, VoiceConfig

pytestmark = pytest.mark.asyncio


async def _seed_whisper_indic_tts_tenant() -> tuple[uuid.UUID, str]:
    tenant_id = uuid.uuid4()
    voice_config_id = uuid.uuid4()
    call_flow_id = uuid.uuid4()
    entry_point = f"emb_{uuid.uuid4().hex[:8]}"

    async with owner_session() as db:
        db.add(Tenant(id=tenant_id, name="Whisper Co", slug=f"whisper-co-{tenant_id.hex[:8]}", status="active"))
        await db.flush()
        db.add(
            VoiceConfig(
                id=voice_config_id,
                tenant_id=tenant_id,
                name="default",
                language="en-IN",
                stt_provider="whisper",
                stt_params={"model": "Systran/faster-whisper-small"},
                tts_provider="indic_tts",
                tts_params={},
                llm_provider="sarvam",
                llm_params={"model": "sarvam-30b"},
                is_default=True,
            )
        )
        await db.flush()
        db.add(
            CallFlow(
                id=call_flow_id,
                tenant_id=tenant_id,
                name="default",
                flow_group_id=call_flow_id,
                version=1,
                status="published",
                flow_json={"type": "prompt", "system_prompt": "You are a test.", "greeting": "hi"},
            )
        )
        await db.flush()
        db.add(
            TelephonyEndpoint(
                id=uuid.uuid4(),
                tenant_id=tenant_id,
                kind="web_embed",
                address=entry_point,
                voice_config_id=voice_config_id,
                call_flow_id=call_flow_id,
                direction="both",
                status="active",
            )
        )
    return tenant_id, entry_point


async def test_runtime_config_resolves_whisper_and_indic_tts_for_a_second_tenant(client, seeded_tenant):
    """Two tenants, two different provider combos, both resolved correctly —
    `seeded_tenant` (all-Sarvam) proves this isn't a single-provider-only path."""
    whisper_tenant_id, whisper_entry_point = await _seed_whisper_indic_tts_tenant()

    sarvam_resp = await client.get("/runtime-config", params={"entry_point": seeded_tenant.entry_point})
    assert sarvam_resp.json()["stt"]["provider"] == "sarvam"
    assert sarvam_resp.json()["tts"]["provider"] == "sarvam"

    whisper_resp = await client.get("/runtime-config", params={"entry_point": whisper_entry_point})
    assert whisper_resp.status_code == 200
    body = whisper_resp.json()
    assert body["tenant_id"] == str(whisper_tenant_id)
    assert body["stt"]["provider"] == "whisper"
    assert body["stt"]["params"]["model"] == "Systran/faster-whisper-small"
    assert body["tts"]["provider"] == "indic_tts"
    # LLM provider can still be shared across tenants with different STT/TTS —
    # this isn't an all-or-nothing provider switch per tenant.
    assert body["llm"]["provider"] == "sarvam"
