# Runbook: RDS failover

Phase 6 (`document/Phases/phase-6-observability-security-and-scale.md` §7
validation criteria: "RDS failover drill (stage) — backend recovers < 60s,
no data loss"). **This runbook describes what to do once the Terraform in
`infra/terraform/` has actually been applied** (it hasn't — no AWS account
exists in this environment, see that directory's own README) — today,
Backend/api talks to the local Docker Postgres
(`Backend/api/docker-compose.yml`), which has no failover concept at all.
Keep this runbook for when RDS is real.

## What Multi-AZ failover actually does

RDS Multi-AZ (the `prod` environment's `infra/terraform/modules/database`
config) keeps a synchronously-replicated standby in a second AZ. On a
primary failure (AZ outage, instance failure, or a manually-triggered
reboot-with-failover), RDS:

1. Promotes the standby to primary (typically 60-120s).
2. **Keeps the same DNS endpoint** — RDS updates the CNAME to point at the
   new primary, so no application config changes.

## What Backend/api needs to do (and already does)

- **Connection pooling with `pool_pre_ping=True`** (`Backend/api/app/db.py`,
  all three engines: `engine_app`, `engine_service`, `engine_owner`) — this
  is already in place and is exactly the setting that matters here: every
  checked-out connection is tested with a cheap query before use, so a
  connection that went stale during the DNS cutover gets transparently
  discarded and replaced rather than raising a confusing error mid-request.
- **No code change needed for a real failover to work correctly** — the
  existing `pool_pre_ping` setting is why. What actually needs verifying is
  operational: does the app recover within the SLA, not whether it needs a
  code fix to do so.

## Failover drill procedure (once RDS exists — `stage` environment only)

1. Confirm `stage`'s RDS instance is Multi-AZ (`infra/terraform/environments/stage`
   — check the `database` module's `multi_az` variable).
2. Note the current primary's AZ (AWS Console or `aws rds describe-db-instances`).
3. Trigger a failover: `aws rds reboot-db-instance --db-instance-identifier
   <id> --force-failover`.
4. From the moment the command is issued, watch:
   - `Backend/api`'s `GET /healthz` (or better, a load-generating script
     hitting `GET /runtime-config` — the hot path) for the error window.
   - `/metrics`' `http_request_duration_seconds` for the 5xx spike/duration.
5. **Pass criteria** (phase-6 doc §7): backend recovers in under 60s, no
   data loss (in-flight writes at the moment of failover may fail — that's
   expected and fine; nothing *committed* before the failover should be
   lost, since RDS Multi-AZ replication is synchronous).
6. Record the actual recovery time and any anomalies in
   `document/Phases/phase-6-observability-security-and-scale.md`'s status
   note or a new dated entry here.

## If it doesn't recover in time

- Check `pool_pre_ping` is actually still `True` in the deployed code (a
  regression here is the single most likely cause of a failed drill).
- Check the app's DB connection timeout settings aren't set so high that a
  hung connection blocks the pool from cycling to a fresh one — not
  currently configured explicitly anywhere in `app/db.py`; asyncpg's
  defaults apply.
