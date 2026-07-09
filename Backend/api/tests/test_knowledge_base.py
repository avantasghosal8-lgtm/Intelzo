from __future__ import annotations

import io

import pytest

pytestmark = pytest.mark.asyncio


async def _create_collection(client, tenant, name="Docs"):
    resp = await client.post("/kb/collections", headers=tenant.auth_headers, json={"name": name})
    assert resp.status_code == 201
    return resp.json()["id"]


def _txt_file(content: str, filename: str = "menu.txt"):
    return {"file": (filename, io.BytesIO(content.encode("utf-8")), "text/plain")}


async def test_create_and_list_collections(client, seeded_tenant):
    await _create_collection(client, seeded_tenant, "Menu & Pricing")
    resp = await client.get("/kb/collections", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 200
    names = [c["name"] for c in resp.json()]
    assert "Menu & Pricing" in names
    assert all(c["document_count"] == 0 for c in resp.json())


async def test_cannot_see_another_tenants_collection(client, seeded_tenant, seeded_tenant_2):
    other_id = await _create_collection(client, seeded_tenant_2)
    resp = await client.get("/kb/documents", headers=seeded_tenant.auth_headers, params={"collection_id": other_id})
    assert resp.status_code == 200
    assert resp.json() == []  # cross-tenant collection_id filters to nothing, doesn't leak or error


async def test_upload_txt_document_and_chunks(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    text = "Margherita pizza costs 250 rupees. " * 50  # long enough to force >1 chunk
    resp = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file(text),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "ready"
    assert body["chunk_count"] > 0

    listed = await client.get(
        "/kb/documents", headers=seeded_tenant.auth_headers, params={"collection_id": collection_id}
    )
    assert len(listed.json()) == 1

    collections = await client.get("/kb/collections", headers=seeded_tenant.auth_headers)
    matching = [c for c in collections.json() if c["id"] == collection_id][0]
    assert matching["document_count"] == 1


async def test_upload_rejects_unsupported_extension(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    resp = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files={"file": ("virus.exe", io.BytesIO(b"whatever"), "application/octet-stream")},
    )
    assert resp.status_code == 422


async def test_upload_rejects_oversized_file(client, seeded_tenant, monkeypatch):
    import app.routers.knowledge_base as kb_router

    monkeypatch.setattr(kb_router, "_MAX_UPLOAD_BYTES", 100)
    collection_id = await _create_collection(client, seeded_tenant)
    resp = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("x" * 200),
    )
    assert resp.status_code == 413


async def test_upload_to_unknown_collection_404(client, seeded_tenant):
    resp = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": "00000000-0000-0000-0000-000000000099"},
        files=_txt_file("hello"),
    )
    assert resp.status_code == 404


async def test_empty_file_marks_document_failed(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    resp = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("   \n\n  "),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "failed"
    assert body["error"]


async def test_delete_document(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    doc = await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("some content here"),
    )
    doc_id = doc.json()["id"]
    delete_resp = await client.delete(f"/kb/documents/{doc_id}", headers=seeded_tenant.auth_headers)
    assert delete_resp.status_code == 204
    listed = await client.get(
        "/kb/documents", headers=seeded_tenant.auth_headers, params={"collection_id": collection_id}
    )
    assert listed.json() == []


async def test_delete_collection_cascades_documents(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("some content here"),
    )
    resp = await client.delete(f"/kb/collections/{collection_id}", headers=seeded_tenant.auth_headers)
    assert resp.status_code == 204

    collections = await client.get("/kb/collections", headers=seeded_tenant.auth_headers)
    assert collection_id not in [c["id"] for c in collections.json()]


async def test_search_finds_relevant_chunk(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("The clinic is open Monday through Saturday, nine to five."),
    )
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("Parking is available behind the building.", "parking.txt"),
    )

    # plainto_tsquery ANDs every term, so the query must only use words that
    # actually appear (post-stemming) in the fixture text below — "clinic"
    # and "open" both do; "hours" deliberately doesn't appear in the fixture
    # and would zero out the match if included here.
    resp = await client.post(
        "/kb/search", headers=seeded_tenant.auth_headers, json={"query": "clinic open", "top_k": 5}
    )
    assert resp.status_code == 200
    results = resp.json()["results"]
    assert len(results) >= 1
    assert "Monday" in results[0]["text"]


async def test_search_scoped_to_tenant(client, seeded_tenant, seeded_tenant_2):
    collection_id = await _create_collection(client, seeded_tenant_2)
    await client.post(
        "/kb/documents",
        headers=seeded_tenant_2.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("secret tenant two pricing information"),
    )
    resp = await client.post(
        "/kb/search", headers=seeded_tenant.auth_headers, json={"query": "secret pricing information"}
    )
    assert resp.status_code == 200
    assert resp.json()["results"] == []


async def test_search_respects_collection_filter(client, seeded_tenant):
    collection_a = await _create_collection(client, seeded_tenant, "A")
    collection_b = await _create_collection(client, seeded_tenant, "B")
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_a},
        files=_txt_file("unique_marker_alpha content here"),
    )
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_b},
        files=_txt_file("unique_marker_alpha content here", "b.txt"),
    )

    resp = await client.post(
        "/kb/search",
        headers=seeded_tenant.auth_headers,
        json={"query": "unique_marker_alpha", "collection_ids": [collection_a]},
    )
    results = resp.json()["results"]
    assert len(results) == 1


async def test_ask_without_sarvam_configured_returns_sources_only(client, seeded_tenant):
    collection_id = await _create_collection(client, seeded_tenant)
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("The clinic is open Monday through Saturday."),
    )
    resp = await client.post("/kb/ask", headers=seeded_tenant.auth_headers, json={"query": "when are you open"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer_available"] is False
    assert body["answer"] is None
    assert len(body["sources"]) >= 1


async def test_ask_with_sarvam_configured_composes_answer(client, seeded_tenant, monkeypatch):
    from app.settings import settings
    from app.sarvam_llm import SarvamLLM

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")

    async def fake_complete(self, *, system, messages):
        return "The clinic is open Monday to Saturday [1]."

    monkeypatch.setattr(SarvamLLM, "complete", fake_complete)

    collection_id = await _create_collection(client, seeded_tenant)
    await client.post(
        "/kb/documents",
        headers=seeded_tenant.auth_headers,
        data={"collection_id": collection_id},
        files=_txt_file("The clinic is open Monday through Saturday."),
    )
    resp = await client.post("/kb/ask", headers=seeded_tenant.auth_headers, json={"query": "when are you open"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer_available"] is True
    assert "Monday to Saturday" in body["answer"]


async def test_ask_with_no_matches_says_so_without_llm_call(client, seeded_tenant, monkeypatch):
    from app.settings import settings

    monkeypatch.setattr(settings, "sarvam_api_key", "test-key")
    resp = await client.post("/kb/ask", headers=seeded_tenant.auth_headers, json={"query": "completely unrelated"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["answer_available"] is True
    assert body["sources"] == []


async def test_viewer_can_read_but_not_upload(client, seeded_tenant_viewer):
    resp = await client.get("/kb/collections", headers=seeded_tenant_viewer.auth_headers)
    assert resp.status_code == 200
    create_resp = await client.post(
        "/kb/collections", headers=seeded_tenant_viewer.auth_headers, json={"name": "x"}
    )
    assert create_resp.status_code == 403
