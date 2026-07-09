"""The critical test named in document/Phases/phase-2-multitenant-backend.md
§7: connect as app_user with tenant A's context, query tenant B's rows on
every tenant-scoped table, expect 0 rows. Also covers the "missing tenant
context fails loudly" requirement.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import owner_session, tenant_session
from app.models import TENANT_SCOPED_TABLES

pytestmark = pytest.mark.asyncio


async def _seed_two_tenants() -> tuple[uuid.UUID, uuid.UUID]:
    """Build a full, realistic row graph for two tenants (A, B) — one row per
    tenant-scoped table, satisfying all foreign keys — via the owner role
    (bypasses RLS, the only place cross-tenant writes are allowed)."""
    tenant_a, tenant_b = uuid.uuid4(), uuid.uuid4()

    async with owner_session() as db:
        # Phase 5: `plans` is global (like `did_pool`), not tenant-scoped —
        # one shared row both tenants' `subscriptions` rows below FK into.
        plan_id = uuid.uuid4()
        await db.execute(
            text(
                "INSERT INTO plans (id, name, price_inr_month, included_call_minutes, "
                "included_tts_chars, included_stt_seconds, overage_policy, is_active) "
                "VALUES (:id, 'RLS Test Plan', 1000, 100, 1000, 1000, '{}', true)"
            ),
            {"id": plan_id},
        )

        for tenant_id, slug in [(tenant_a, "tenant-a"), (tenant_b, "tenant-b")]:
            await db.execute(
                text("INSERT INTO tenants (id, name, slug, status) VALUES (:id, :name, :slug, 'active')"),
                {"id": tenant_id, "name": slug, "slug": slug},
            )
            user_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO users (id, tenant_id, email, password_hash, role) "
                    "VALUES (:id, :tid, :email, 'x', 'owner')"
                ),
                {"id": user_id, "tid": tenant_id, "email": f"owner@{slug}.test"},
            )
            vc_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO voice_configs (id, tenant_id, name, language, stt_provider, "
                    "stt_params, tts_provider, tts_params, llm_provider, llm_params, is_default) "
                    "VALUES (:id, :tid, 'default', 'hi-IN', 'sarvam', '{}', 'sarvam', '{}', "
                    "'sarvam', '{}', true)"
                ),
                {"id": vc_id, "tid": tenant_id},
            )
            cf_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO call_flows (id, tenant_id, name, flow_group_id, version, status, flow_json) "
                    "VALUES (:id, :tid, 'default', :id, 1, 'published', '{}')"
                ),
                {"id": cf_id, "tid": tenant_id},
            )
            ep_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO telephony_endpoints (id, tenant_id, kind, address, "
                    "voice_config_id, call_flow_id, direction, status) "
                    "VALUES (:id, :tid, 'web_embed', :addr, :vc, :cf, 'both', 'active')"
                ),
                {"id": ep_id, "tid": tenant_id, "addr": f"emb_{slug}", "vc": vc_id, "cf": cf_id},
            )
            call_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO calls (id, tenant_id, endpoint_id, direction, status) "
                    "VALUES (:id, :tid, :ep, 'inbound', 'completed')"
                ),
                {"id": call_id, "tid": tenant_id, "ep": ep_id},
            )
            await db.execute(
                text(
                    "INSERT INTO transcripts (id, tenant_id, call_id, seq, speaker, text) "
                    "VALUES (:id, :tid, :cid, 1, 'user', 'hello')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": call_id},
            )
            await db.execute(
                text(
                    "INSERT INTO usage_events (id, tenant_id, call_id, provider, metric, "
                    "quantity, occurred_at) VALUES (:id, :tid, :cid, 'sarvam_stt', "
                    "'stt_seconds', 1.0, :now)"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": call_id, "now": datetime.now(UTC)},
            )
            await db.execute(
                text(
                    "INSERT INTO usage_metrics_monthly (tenant_id, month, calls_count, "
                    "call_minutes, stt_seconds, tts_characters, llm_tokens) "
                    "VALUES (:tid, '2026-07', 1, 0, 0, 0, 0)"
                ),
                {"tid": tenant_id},
            )
            await db.execute(
                text(
                    "INSERT INTO api_keys (id, tenant_id, name, key_hash, scopes) "
                    "VALUES (:id, :tid, 'default', 'hash', '[]')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id},
            )
            kb_collection_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO kb_collections (id, tenant_id, name) VALUES (:id, :tid, 'default')"
                ),
                {"id": kb_collection_id, "tid": tenant_id},
            )
            kb_document_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO kb_documents (id, tenant_id, collection_id, title, mime, "
                    "size_bytes, status) VALUES (:id, :tid, :cid, 'doc.txt', '.txt', 10, 'ready')"
                ),
                {"id": kb_document_id, "tid": tenant_id, "cid": kb_collection_id},
            )
            await db.execute(
                text(
                    "INSERT INTO kb_chunks (id, tenant_id, document_id, seq, text) "
                    "VALUES (:id, :tid, :did, 0, 'hello world')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "did": kb_document_id},
            )
            connector_id = uuid.uuid4()
            await db.execute(
                text(
                    "INSERT INTO connectors (id, tenant_id, type, name, config) "
                    "VALUES (:id, :tid, 'webhook', 'default', '{}')"
                ),
                {"id": connector_id, "tid": tenant_id},
            )
            await db.execute(
                text(
                    "INSERT INTO action_runs (id, tenant_id, connector_id, trigger, request_summary) "
                    "VALUES (:id, :tid, :cid, 'test', '{}')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": connector_id},
            )
            await db.execute(
                text(
                    "INSERT INTO automations (id, tenant_id, name, trigger_filter, connector_id, action_template) "
                    "VALUES (:id, :tid, 'default', '{}', :cid, '{}')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": connector_id},
            )
            await db.execute(
                text(
                    "INSERT INTO call_analyses (id, tenant_id, call_id, summary, sentiment, model) "
                    "VALUES (:id, :tid, :cid, 'summary', 'neutral', 'sarvam-30b')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": call_id},
            )
            await db.execute(
                text(
                    "INSERT INTO subscriptions (id, tenant_id, plan_id, period_start, period_end, status, source) "
                    "VALUES (:id, :tid, :pid, :now, :now, 'active', 'manual')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "pid": plan_id, "now": datetime.now(UTC)},
            )
            await db.execute(
                text(
                    "INSERT INTO invoices (id, tenant_id, month, plan_amount_inr, overage_amount_inr, "
                    "line_items, status) VALUES (:id, :tid, '2026-07', 1000, 0, '[]', 'draft')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id},
            )
            await db.execute(
                text(
                    "INSERT INTO usage_alerts (id, tenant_id, month, metric, threshold_pct) "
                    "VALUES (:id, :tid, '2026-07', 'call_minutes', 80)"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id},
            )
            await db.execute(
                text(
                    "INSERT INTO audit_log (id, tenant_id, actor_type, actor_id, action, target_type, target_id) "
                    "VALUES (:id, :tid, 'user', 'x', 'test.seeded', 'test', 'x')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id},
            )
            # Phase 7 (document/Phases/phase-7-live-workflow-execution-and-actions.md
            # §6c): call_captures FKs to call_flows, not calls, for its
            # "which form was this" pin — reuses cf_id from above.
            await db.execute(
                text(
                    "INSERT INTO call_captures (id, tenant_id, call_id, call_flow_id, data) "
                    "VALUES (:id, :tid, :cid, :cfid, '{}')"
                ),
                {"id": uuid.uuid4(), "tid": tenant_id, "cid": call_id, "cfid": cf_id},
            )

    return tenant_a, tenant_b


@pytest.mark.parametrize("table", TENANT_SCOPED_TABLES)
async def test_tenant_a_cannot_see_tenant_b_rows(table: str) -> None:
    tenant_a, tenant_b = await _seed_two_tenants()

    async with tenant_session(str(tenant_a)) as db:
        result = await db.execute(text(f"SELECT * FROM {table} WHERE tenant_id != :a"), {"a": tenant_a})
        rows = result.fetchall()

    assert rows == [], (
        f"RLS leak on {table}: tenant A's session saw {len(rows)} row(s) belonging to "
        f"other tenants (should be 0)"
    )


@pytest.mark.parametrize("table", TENANT_SCOPED_TABLES)
async def test_tenant_a_only_sees_its_own_rows(table: str) -> None:
    tenant_a, _tenant_b = await _seed_two_tenants()

    async with tenant_session(str(tenant_a)) as db:
        result = await db.execute(text(f"SELECT tenant_id FROM {table}"))
        rows = result.fetchall()

    assert len(rows) >= 1, f"expected at least tenant A's own seeded row in {table}"
    assert all(row.tenant_id == tenant_a for row in rows), (
        f"{table}: tenant A's session saw a row not belonging to tenant A"
    )


async def test_tenants_table_itself_is_isolated() -> None:
    tenant_a, tenant_b = await _seed_two_tenants()

    async with tenant_session(str(tenant_a)) as db:
        result = await db.execute(text("SELECT id FROM tenants"))
        rows = result.fetchall()

    assert [r.id for r in rows] == [tenant_a]


async def test_missing_tenant_context_fails_loudly() -> None:
    """No SET LOCAL app.tenant_id at all — current_setting() with no
    missing_ok flag must raise, not silently return all/no rows."""
    await _seed_two_tenants()

    from app.db import SessionApp

    async with SessionApp() as db, db.begin():
        with pytest.raises(DBAPIError):
            await db.execute(text("SELECT * FROM calls"))
