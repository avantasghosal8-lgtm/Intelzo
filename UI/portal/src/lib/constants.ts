export const SESSION_COOKIE = "intelzo_session";
// Matches Backend/api/app/settings.py's jwt_expires_minutes default (24h).
export const SESSION_COOKIE_MAX_AGE_SECONDS = 60 * 60 * 24;

// Phase 5 (document/Phases/phase-5-usage-billing-and-costs.md §3a): a
// structurally separate cookie/session from SESSION_COOKIE above — a
// platform-admin JWT and a tenant JWT must never be read from the same
// cookie, or a stale one could get sent to the wrong backend auth surface.
export const PLATFORM_ADMIN_SESSION_COOKIE = "intelzo_platform_admin_session";
