from __future__ import annotations

import io
import json

import pytest

pytestmark = pytest.mark.asyncio


def _workflow_flow_json(**overrides) -> dict:
    base = {
        "type": "workflow",
        "settings": {"persona_prompt": "You are Riya, a receptionist."},
        "variables": [{"name": "customer_name", "description": "Caller's name"}],
        "nodes": [
            {"id": "start", "kind": "start", "greeting": "Hi, thanks for calling!"},
            {
                "id": "collect",
                "kind": "conversation",
                "objective": "Get the caller's name.",
                "collect": ["customer_name"],
            },
            {"id": "end", "kind": "end", "closing": "Bye {{customer_name}}!"},
        ],
        "edges": [{"from": "start", "to": "collect"}, {"from": "collect", "to": "end"}],
    }
    base.update(overrides)
    return base


async def test_list_returns_only_own_tenants_flows(client, seeded_tenant):
    resp = await client.get("/call-flows", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    ids = [f["id"] for f in resp.json()]
    assert str(seeded_tenant.call_flow_id) in ids


async def test_create_then_get(client, seeded_tenant):
    create_resp = await client.post(
        "/call-flows",
        headers=seeded_tenant.auth_headers,
        json={"name": "second", "flow_json": {"type": "prompt", "system_prompt": "x", "greeting": "y"}},
    )
    assert create_resp.status_code == 201
    body = create_resp.json()
    assert body["version"] == 1
    assert body["status"] == "draft"
    # A brand-new flow starts its own lineage: flow_group_id == id.
    assert body["flow_group_id"] == body["id"]

    get_resp = await client.get(f"/call-flows/{body['id']}", headers=seeded_tenant.auth_headers)
    assert get_resp.status_code == 200


async def test_create_rejects_malformed_flow_json(client, seeded_tenant):
    resp = await client.post(
        "/call-flows",
        headers=seeded_tenant.auth_headers,
        json={"name": "bad", "flow_json": {"type": "prompt", "system_prompt": "x"}},  # missing greeting
    )
    assert resp.status_code == 422


async def test_create_rejects_unknown_flow_type(client, seeded_tenant):
    resp = await client.post(
        "/call-flows",
        headers=seeded_tenant.auth_headers,
        json={"name": "bad", "flow_json": {"type": "not-a-real-type"}},
    )
    assert resp.status_code == 422


async def test_cannot_see_another_tenants_flow(client, seeded_tenant, seeded_tenant_2):
    resp = await client.get(
        f"/call-flows/{seeded_tenant_2.call_flow_id}", headers=seeded_tenant.auth_headers
    )
    assert resp.status_code == 404


async def test_viewer_cannot_create(client, seeded_tenant_viewer):
    resp = await client.post(
        "/call-flows",
        headers=seeded_tenant_viewer.auth_headers,
        json={"name": "x", "flow_json": {"type": "prompt", "system_prompt": "x", "greeting": "y"}},
    )
    assert resp.status_code == 403


async def test_cannot_update_published_flow(client, seeded_tenant):
    # seeded_tenant.call_flow_id is created already-published by conftest.
    resp = await client.patch(
        f"/call-flows/{seeded_tenant.call_flow_id}",
        headers=seeded_tenant.auth_headers,
        json={"name": "renamed", "flow_json": {"type": "prompt", "system_prompt": "x", "greeting": "y"}},
    )
    assert resp.status_code == 409


async def test_publishing_a_different_lineage_does_not_archive_the_original(client, seeded_tenant):
    # Phase 3.2: publishing is per-lineage now, not tenant-wide — an
    # unrelated flow (its own, brand-new flow_group_id) publishing
    # shouldn't touch any other lineage's status.
    create_resp = await client.post(
        "/call-flows",
        headers=seeded_tenant.auth_headers,
        json={"name": "second", "flow_json": {"type": "prompt", "system_prompt": "x", "greeting": "y"}},
    )
    new_id = create_resp.json()["id"]

    publish_resp = await client.post(
        f"/call-flows/{new_id}/publish", headers=seeded_tenant.auth_headers
    )
    assert publish_resp.status_code == 200
    assert publish_resp.json()["status"] == "published"

    original = await client.get(
        f"/call-flows/{seeded_tenant.call_flow_id}", headers=seeded_tenant.auth_headers
    )
    assert original.json()["status"] == "published"  # untouched — different lineage


async def test_publishing_new_draft_archives_and_repoints_same_lineage(client, seeded_tenant):
    draft_resp = await client.post(
        f"/call-flows/{seeded_tenant.call_flow_id}/new-draft", headers=seeded_tenant.auth_headers
    )
    draft_id = draft_resp.json()["id"]
    assert draft_resp.json()["flow_group_id"] == str(seeded_tenant.call_flow_id)

    publish_resp = await client.post(
        f"/call-flows/{draft_id}/publish", headers=seeded_tenant.auth_headers
    )
    assert publish_resp.status_code == 200
    assert publish_resp.json()["status"] == "published"

    original = await client.get(
        f"/call-flows/{seeded_tenant.call_flow_id}", headers=seeded_tenant.auth_headers
    )
    assert original.json()["status"] == "archived"

    endpoint = await client.get("/telephony-endpoints", headers=seeded_tenant.auth_headers)
    matching = [e for e in endpoint.json() if e["id"] == str(seeded_tenant.endpoint_id)][0]
    assert matching["call_flow_id"] == draft_id  # repointed onto the new head


async def test_publish_invalidates_runtime_config_cache(client, seeded_tenant):
    warm = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert warm.json()["flow"]["greeting"] == "hi"

    draft = await client.post(
        f"/call-flows/{seeded_tenant.call_flow_id}/new-draft", headers=seeded_tenant.auth_headers
    )
    draft_id = draft.json()["id"]
    await client.patch(
        f"/call-flows/{draft_id}",
        headers=seeded_tenant.auth_headers,
        json={"name": "default", "flow_json": {"type": "prompt", "system_prompt": "x", "greeting": "updated"}},
    )
    publish_resp = await client.post(
        f"/call-flows/{draft_id}/publish", headers=seeded_tenant.auth_headers
    )
    assert publish_resp.status_code == 200

    # Without invalidate_runtime_config_cache (and without the repoint-onto-
    # new-head logic), this would still return "hi" from the `warm` call.
    refreshed = await client.get(
        "/runtime-config",
        params={"tenant_id": str(seeded_tenant.tenant_id), "entry_point": seeded_tenant.entry_point},
    )
    assert refreshed.json()["flow"]["greeting"] == "updated"


async def test_new_draft_increments_version(client, seeded_tenant):
    resp = await client.post(
        f"/call-flows/{seeded_tenant.call_flow_id}/new-draft", headers=seeded_tenant.auth_headers
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["version"] == 2
    assert body["status"] == "draft"
    assert body["name"] == "default"
    assert body["flow_group_id"] == str(seeded_tenant.call_flow_id)


# -- validate ------------------------------------------------------------


async def test_validate_valid_workflow_flow(client, seeded_tenant):
    resp = await client.post(
        "/call-flows/validate",
        headers=seeded_tenant.auth_headers,
        json={"flow_json": _workflow_flow_json()},
    )
    assert resp.status_code == 200
    assert resp.json() == {"valid": True, "issues": []}


async def test_validate_catches_missing_end_node(client, seeded_tenant):
    flow = _workflow_flow_json()
    flow["nodes"] = [n for n in flow["nodes"] if n["kind"] != "end"]
    flow["edges"] = [{"from": "start", "to": "collect"}]
    resp = await client.post(
        "/call-flows/validate", headers=seeded_tenant.auth_headers, json={"flow_json": flow}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert any(i["code"] == "missing_end" for i in body["issues"])


async def test_validate_catches_schema_errors(client, seeded_tenant):
    resp = await client.post(
        "/call-flows/validate",
        headers=seeded_tenant.auth_headers,
        json={"flow_json": {"type": "workflow"}},  # missing required fields
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert any(i["code"] == "schema_error" for i in body["issues"])


async def test_publish_blocked_by_workflow_validation_issues(client, seeded_tenant):
    flow = _workflow_flow_json()
    flow["nodes"] = [n for n in flow["nodes"] if n["kind"] != "end"]
    flow["edges"] = [{"from": "start", "to": "collect"}]
    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "broken", "flow_json": flow}
    )
    flow_id = create_resp.json()["id"]

    publish_resp = await client.post(
        f"/call-flows/{flow_id}/publish", headers=seeded_tenant.auth_headers
    )
    assert publish_resp.status_code == 422


# -- simulate --------------------------------------------------------------


async def test_simulate_501_when_sarvam_not_configured(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    # Pin both LLM keys blank — the dev box's .env.local may carry real ones
    # (this test asserts the unconfigured-deployment gate, not the ambient env).
    monkeypatch.setattr(settings, "sarvam_api_key", "")
    monkeypatch.setattr(settings, "anthropic_api_key", "")
    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "wf", "flow_json": _workflow_flow_json()}
    )
    flow_id = create_resp.json()["id"]
    resp = await client.post(
        f"/call-flows/{flow_id}/simulate", headers=seeded_tenant.auth_headers, json={}
    )
    assert resp.status_code == 501


async def test_simulate_400_for_prompt_type_flow(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    resp = await client.post(
        f"/call-flows/{seeded_tenant.call_flow_id}/simulate",
        headers=seeded_tenant.auth_headers,
        json={},
    )
    assert resp.status_code == 400


async def test_simulate_happy_path_start_then_step(client, seeded_tenant, monkeypatch):
    from app.settings import settings
    from app.sarvam_llm import SarvamLLM

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    responses = iter(
        [
            "Nice to meet you — what's your name?",
            json.dumps({"reply": "Nice to meet you, Arjun!", "variables": {"customer_name": "Arjun"}}),
        ]
    )

    async def fake_complete(self, *, system, messages):
        return next(responses)

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "wf", "flow_json": _workflow_flow_json()}
    )
    flow_id = create_resp.json()["id"]

    start_resp = await client.post(
        f"/call-flows/{flow_id}/simulate", headers=seeded_tenant.auth_headers, json={}
    )
    assert start_resp.status_code == 200
    started = start_resp.json()
    assert started["current_node"] == "collect"
    assert not started["done"]
    assert "Hi, thanks for calling!" in started["reply"]
    session_id = started["session_id"]

    step_resp = await client.post(
        f"/call-flows/{flow_id}/simulate",
        headers=seeded_tenant.auth_headers,
        json={"session_id": session_id, "message": "I'm Arjun"},
    )
    assert step_resp.status_code == 200
    finished = step_resp.json()
    assert finished["done"] is True
    assert finished["variables"]["customer_name"] == "Arjun"
    assert "Bye Arjun!" in finished["reply"]


async def test_simulate_unknown_session_id_returns_404(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "wf", "flow_json": _workflow_flow_json()}
    )
    flow_id = create_resp.json()["id"]
    resp = await client.post(
        f"/call-flows/{flow_id}/simulate",
        headers=seeded_tenant.auth_headers,
        json={"session_id": "not-a-real-session", "message": "hi"},
    )
    assert resp.status_code == 404


# -- Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md):
# the simulator's preview must match what a live call actually does, so
# Knowledge/Lookup nodes are wired to real search/dispatch here too. --------


async def test_simulate_lookup_node_hits_real_connector(client, seeded_tenant, monkeypatch):
    import httpx

    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    monkeypatch.setattr(settings, "credentials_encryption_key", "irrelevant-here-no-credentials-used")

    connector_resp = await client.post(
        "/connectors",
        headers=seeded_tenant.auth_headers,
        json={
            "type": "api_lookup",
            "name": "PMS",
            "config": {"url": "https://pms.example.test/availability", "method": "GET", "auth_type": "none"},
        },
    )
    connector_id = connector_resp.json()["id"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"available": True})

    real_async_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: real_async_client(transport=httpx.MockTransport(handler), **kw))

    flow_json = {
        "type": "workflow",
        "settings": {"persona_prompt": "x"},
        "variables": [{"name": "room_available", "type": "boolean"}],
        "nodes": [
            {"id": "start", "kind": "start", "greeting": "hi"},
            {
                "id": "check",
                "kind": "lookup",
                "connector_id": connector_id,
                "request_template": {"date": "2026-08-20"},
                "response_mapping": {"available": "room_available"},
                "to": "end",
                "on_error": "end",
            },
            {"id": "end", "kind": "end", "closing": "Available: {{room_available}}"},
        ],
        "edges": [{"from": "start", "to": "check"}],
    }
    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "wf", "flow_json": flow_json}
    )
    flow_id = create_resp.json()["id"]

    resp = await client.post(f"/call-flows/{flow_id}/simulate", headers=seeded_tenant.auth_headers, json={})
    assert resp.status_code == 200
    body = resp.json()
    assert body["variables"]["room_available"] is True
    assert "Available: True" in body["reply"]


async def test_simulate_knowledge_node_grounds_from_real_kb_search(client, seeded_tenant, monkeypatch):
    from app.sarvam_llm import SarvamLLM
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    collection_resp = await client.post("/kb/collections", headers=seeded_tenant.auth_headers, json={"name": "FAQ"})
    collection_id = collection_resp.json()["id"]
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files={"file": ("hours.txt", io.BytesIO(b"The clinic is open Monday through Saturday."), "text/plain")},
    )

    # A Knowledge node grounds on the *caller's own* last utterance — it
    # needs to sit after a conversation turn has actually happened, not
    # immediately at call start (nothing to search for yet at that point).
    # Three LLM calls happen before the assertion: "ask"'s opening line,
    # "ask"'s turn-reply to the caller's question, then "faq"'s opening
    # line (the one whose system prompt actually carries the grounding).
    responses = iter(["What would you like to know?", "One moment.", "We're open Monday to Saturday!"])
    captured_systems = []

    async def fake_complete(self, *, system, messages):
        captured_systems.append(system)
        return next(responses)

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    flow_json = {
        "type": "workflow",
        "settings": {"persona_prompt": "x"},
        "nodes": [
            {"id": "start", "kind": "start", "greeting": "hi"},
            {"id": "ask", "kind": "conversation", "objective": "ask what they want to know"},
            {"id": "kb", "kind": "knowledge", "collections": [collection_id], "fallback": "faq"},
            {"id": "faq", "kind": "conversation", "objective": "answer FAQ about hours"},
            {"id": "end", "kind": "end", "closing": "bye"},
        ],
        "edges": [{"from": "start", "to": "ask"}, {"from": "ask", "to": "kb"}],
    }
    create_resp = await client.post(
        "/call-flows", headers=seeded_tenant.auth_headers, json={"name": "wf", "flow_json": flow_json}
    )
    flow_id = create_resp.json()["id"]

    start_resp = await client.post(f"/call-flows/{flow_id}/simulate", headers=seeded_tenant.auth_headers, json={})
    session_id = start_resp.json()["session_id"]

    step_resp = await client.post(
        f"/call-flows/{flow_id}/simulate",
        headers=seeded_tenant.auth_headers,
        json={"session_id": session_id, "message": "is the clinic open on Saturday?"},
    )
    assert step_resp.status_code == 200
    assert any("Monday through Saturday" in s for s in captured_systems)
