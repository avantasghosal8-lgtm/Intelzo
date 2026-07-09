# Runbook: tenant offboarding

Phase 6 (`document/Phases/phase-6-observability-security-and-scale.md` §4:
"tenant offboarding (export + delete)"). Two separate phases — export what's
worth keeping *before* running the delete script; the script does not
export anything itself.

## 1. Export (do this first — it's irreversible after step 2)

As that tenant's owner (or a platform admin acting on their behalf):

- **Calls:** `GET /calls/export.csv` (existing CSV export, Phase 3.1) — every
  call's metadata (not full transcripts).
- **Transcripts / call analysis:** no bulk export exists yet — pull
  individually via `GET /calls/{id}` + `GET /calls/{id}/analysis` for
  anything specifically worth keeping (this is a real gap, not just a
  missing convenience — see `document/Phases/phase-3.5-call-intelligence.md`'s
  status note).
- **Recordings:** `GET /calls/{id}/recording-url` per call, before running
  the delete script below — once it runs, the S3 objects are gone.
- **Audit trail:** `GET /audit-log` (Phase 6) — the tenant's own
  who-did-what history, useful as a final record of the account before it's
  deleted.
- **Invoices/billing history:** `GET /admin/invoices?tenant_id=<id>`
  (platform-admin only) — finance's own record, independent of anything
  above.

## 2. Delete

```bash
cd Backend/api
# Dry run first — always. Prints a row count per table, deletes nothing.
uv run python scripts/offboard_tenant.py --tenant-id <uuid>

# Review the counts, then actually delete:
uv run python scripts/offboard_tenant.py --tenant-id <uuid> --yes
```

What it does (see the script's own docstring for the exact FK-safe deletion
order): deletes every row across all 19 tenant-scoped tables
(`app/models.py::TENANT_SCOPED_TABLES`) for that tenant, deletes any S3
recording objects (`Backend/api/app/object_storage.py`), then deletes the
`tenants` row itself. Runs inside a single transaction per phase (dry-run
count query, then the actual deletes) — a failure partway through the
delete phase should not leave the tenant half-deleted, but this hasn't been
drilled against a real failure injection, only normal-path tested.

**Not handled by this script** (do these separately, if applicable):
- **Phone numbers** (`did_pool` rows assigned to the tenant) — these are
  platform-owned inventory, not tenant-scoped data; release them via
  `POST /did-pool/{number}/release` *before* running the offboard script
  (once the tenant row is gone, the tenant can no longer call that route
  itself — a platform admin would need a separate path, which doesn't
  exist yet).
- **Platform-admin-issued invoices already marked `paid`** — this script
  deletes them along with everything else; if finance needs to keep paid
  invoice records past a tenant's deletion for accounting/compliance
  reasons, export them first (step 1) — there's no "soft delete, keep
  billing history forever" mode.

## Why no cascade deletes

None of the tenant-scoped foreign keys are declared `ON DELETE CASCADE`
(see any `alembic/versions/*.py` migration's `ForeignKeyConstraint` calls) —
deliberate, so an application bug that accidentally deletes one `tenants`
row can't silently cascade into deleting everything that tenant ever did.
Offboarding is the one legitimate case that *does* want the full cascade,
which is why it's a dedicated script with its own explicit FK-ordered
delete list, not a database-level `ON DELETE CASCADE` a bug could trigger
by accident.
