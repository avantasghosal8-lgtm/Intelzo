# Runbook: secret rotation

Phase 6 (`document/Phases/phase-6-observability-security-and-scale.md` §4:
"service tokens scoped and rotated"). Covers the three rotatable secrets in
`Backend/api/app/settings.py` — they don't all rotate the same way.

## `jwt_secret` (portal JWTs + platform-admin JWTs)

Zero-downtime, current/previous pattern (`app/auth.py::_decode_with_rotation`):

1. Set `jwt_secret_previous` to the **current** (soon-to-be-old) `jwt_secret`
   value.
2. Set `jwt_secret` to a brand-new value.
3. Deploy both at once. `decode_jwt`/`decode_platform_admin_jwt` try the new
   secret first, then fall back to `jwt_secret_previous` — every
   already-issued token (portal sessions and platform-admin sessions alike)
   keeps validating without anyone being logged out.
4. New tokens (`issue_jwt`/`issue_platform_admin_jwt`) are only ever signed
   with the current secret, never `jwt_secret_previous` — so the fallback
   only exists to honor tokens issued *before* the rotation.
5. Wait at least `jwt_expires_minutes` (24h by default) after step 3 — every
   pre-rotation token has now expired naturally.
6. Remove `jwt_secret_previous` (set it back to blank) and deploy again.
   Rotation complete.

**Compromise (not routine rotation):** if `jwt_secret` is suspected leaked,
skip the grace window — rotate immediately with `jwt_secret_previous`
*blank*. Every existing session is force-invalidated (all portal users and
platform admins have to log in again) — that's the correct trade-off for a
suspected compromise, unlike routine rotation.

## `service_token` (agent / internal-caller auth)

Same current/previous pattern (`app/auth.py::require_service_token`):

1. Set `service_token_previous` to the current value, `service_token` to a
   new one, deploy Backend/api.
2. Update `AI/agent`'s `SERVICE_TOKEN` env var (and
   `AI/services/telephony-gateway` if it ever calls internal routes
   directly) to the new value — they can update on their own schedule
   during the rotation window since the old value still works.
3. Once every caller is confirmed on the new token, clear
   `service_token_previous`.

## `credentials_encryption_key` (Fernet key — connector credentials at rest)

**No rotation support exists.** This key *decrypts* already-stored
`connectors.credentials_encrypted` blobs (Phase 3.4) — unlike the two
secrets above, there's no "try current, then previous" fallback for
decryption today. Rotating this key without a migration step means every
existing connector's stored credentials become permanently unreadable.

If this key must change (suspected compromise, or routine hygiene):
1. For every tenant, decrypt each connector's credentials under the *old*
   key and re-encrypt under the *new* one (a one-off migration script — not
   built yet, since no rotation need has come up; would live alongside
   `scripts/`) before deploying the new key.
2. Or, simpler but more disruptive: ask every tenant to re-enter connector
   credentials from scratch after the key changes (`PATCH /connectors/{id}`
   with `credentials` set).

## `SARVAM_API_KEY` / `plivo_auth_token` / etc. (vendor API keys)

Not app-level rotation — these are checked at the vendor's own API on every
call, so rotating is just "update the env var, restart the process that
reads it" (`Backend/api/.env.local`, `AI/agent/.env.local`) — no grace
window needed since the vendor itself decides which key is currently valid.
