from __future__ import annotations

import pytest

pytestmark = pytest.mark.asyncio


async def test_list_returns_only_own_tenants_configs(client, seeded_tenant):
    resp = await client.get("/voice-configs", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    ids = [c["id"] for c in resp.json()]
    assert str(seeded_tenant.voice_config_id) in ids


async def test_create_then_get(client, seeded_tenant):
    create_resp = await client.post(
        "/voice-configs",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "alt",
            "language": "en-IN",
            "stt_provider": "whisper",
            "stt_params": {"model": "Systran/faster-whisper-small"},
            "tts_provider": "indic_tts",
            "tts_params": {},
            "llm_provider": "sarvam",
            "llm_params": {"model": "sarvam-30b"},
        },
    )
    assert create_resp.status_code == 201
    new_id = create_resp.json()["id"]

    get_resp = await client.get(f"/voice-configs/{new_id}", headers=seeded_tenant.auth_headers)
    assert get_resp.status_code == 200
    assert get_resp.json()["stt_provider"] == "whisper"


async def test_cannot_see_another_tenants_voice_config(client, seeded_tenant, seeded_tenant_2):
    resp = await client.get(
        f"/voice-configs/{seeded_tenant_2.voice_config_id}", headers=seeded_tenant.auth_headers
    )
    assert resp.status_code == 404


async def test_viewer_role_cannot_create(client, seeded_tenant_viewer):
    resp = await client.post(
        "/voice-configs",
        headers=seeded_tenant_viewer.auth_headers,
        json={
            "name": "x",
            "language": "hi-IN",
            "stt_provider": "sarvam",
            "stt_params": {},
            "tts_provider": "sarvam",
            "tts_params": {},
            "llm_provider": "sarvam",
            "llm_params": {},
        },
    )
    assert resp.status_code == 403


async def test_delete_unreferenced_config_then_404(client, seeded_tenant):
    # seeded_tenant.voice_config_id is in use by its telephony endpoint —
    # create a second, unreferenced one to test a plain successful delete.
    create_resp = await client.post(
        "/voice-configs",
        headers=seeded_tenant.auth_headers,
        json={
            "name": "unreferenced",
            "language": "hi-IN",
            "stt_provider": "sarvam",
            "stt_params": {},
            "tts_provider": "sarvam",
            "tts_params": {},
            "llm_provider": "sarvam",
            "llm_params": {},
        },
    )
    new_id = create_resp.json()["id"]

    delete_resp = await client.delete(f"/voice-configs/{new_id}", headers=seeded_tenant.auth_headers)
    assert delete_resp.status_code == 204
    get_resp = await client.get(f"/voice-configs/{new_id}", headers=seeded_tenant.auth_headers)
    assert get_resp.status_code == 404


async def test_delete_referenced_config_returns_409(client, seeded_tenant):
    # seeded_tenant.voice_config_id IS in use by seeded_tenant's telephony
    # endpoint — deleting it must fail cleanly, not 500 or silently cascade.
    delete_resp = await client.delete(
        f"/voice-configs/{seeded_tenant.voice_config_id}", headers=seeded_tenant.auth_headers
    )
    assert delete_resp.status_code == 409
    # and it must still actually exist afterward
    get_resp = await client.get(
        f"/voice-configs/{seeded_tenant.voice_config_id}", headers=seeded_tenant.auth_headers
    )
    assert get_resp.status_code == 200
