"""Tenant offboarding (Phase 6, document/Phases/phase-6-observability-security-and-scale.md
§4 runbook: "tenant offboarding (export + delete)"). Permanently deletes
every row belonging to one tenant plus its S3 recordings, in FK-dependency
order (child tables first) — Postgres doesn't cascade these DELETEs on its
own since none of the tenant-scoped FKs are declared ON DELETE CASCADE (see
models.py — deliberate, so an app-level bug can't silently mass-delete).

Export first: this script does NOT export anything — pull the tenant's data
out via the real API before running this (GET /calls/export.csv, GET
/calls/{id}/recording-url for anything worth keeping, GET /audit-log for a
final record of what happened to the account). See
document/Runbooks/tenant-offboarding.md for the full procedure.

Run (dry run by default, shows row counts, deletes nothing):
    uv run python scripts/offboard_tenant.py --tenant-id <uuid>

Run for real:
    uv run python scripts/offboard_tenant.py --tenant-id <uuid> --yes
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import uuid

sys.path.insert(0, ".")

from sqlalchemy import select, text

from app.db import owner_session
from app.models import Call, Tenant
from app.object_storage import get_s3_client, is_configured
from app.settings import settings

# Child tables first — nothing later in this list has anything earlier in
# it as a foreign key. See this script's own module docstring / the
# accompanying runbook for the FK graph this order was derived from.
_DELETE_ORDER = [
    "transcripts",
    "usage_events",
    "action_runs",
    "call_analyses",
    "automations",
    "kb_chunks",
    "calls",
    "kb_documents",
    "connectors",
    "telephony_endpoints",
    "usage_metrics_monthly",
    "api_keys",
    "subscriptions",
    "invoices",
    "usage_alerts",
    "audit_log",
    "voice_configs",
    "call_flows",
    "kb_collections",
    "users",
]


async def _delete_recordings(tenant_id: uuid.UUID) -> int:
    if not is_configured():
        return 0
    async with owner_session() as db:
        result = await db.execute(
            select(Call.recording_s3_key).where(
                Call.tenant_id == tenant_id, Call.recording_s3_key.is_not(None)
            )
        )
        keys = [row[0] for row in result.all()]

    client = get_s3_client()
    for key in keys:
        client.delete_object(Bucket=settings.object_storage_bucket, Key=key)
    return len(keys)


async def offboard(tenant_id: uuid.UUID, *, dry_run: bool) -> None:
    async with owner_session() as db:
        tenant = await db.get(Tenant, tenant_id)
        if tenant is None:
            print(f"No tenant with id={tenant_id} — nothing to do.")
            return

        print(f"Tenant: {tenant.name!r} (slug={tenant.slug!r}, status={tenant.status!r})\n")
        for table in _DELETE_ORDER:
            count = (
                await db.execute(
                    text(f"SELECT count(*) FROM {table} WHERE tenant_id = :tid"), {"tid": tenant_id}
                )
            ).scalar_one()
            print(f"  {table}: {count} row(s)")

    if dry_run:
        print("\nDry run — nothing deleted. Re-run with --yes to actually offboard this tenant.")
        return

    deleted_recordings = await _delete_recordings(tenant_id)
    print(f"\nDeleted {deleted_recordings} recording object(s) from object storage.")

    async with owner_session() as db:
        for table in _DELETE_ORDER:
            await db.execute(text(f"DELETE FROM {table} WHERE tenant_id = :tid"), {"tid": tenant_id})
        await db.execute(text("DELETE FROM tenants WHERE id = :tid"), {"tid": tenant_id})

    print("Tenant and all associated rows deleted.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tenant-id", required=True, type=uuid.UUID)
    parser.add_argument("--yes", action="store_true", help="actually delete — omit for a dry-run row count only")
    args = parser.parse_args()
    asyncio.run(offboard(args.tenant_id, dry_run=not args.yes))


if __name__ == "__main__":
    main()
