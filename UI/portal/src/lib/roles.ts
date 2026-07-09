import type { Role } from "@/types/api";

// Mirrors Backend/api/app/auth.py's _ROLE_RANK exactly — every route the
// nav hides is still independently enforced by the backend's own
// require_role, this is UX only.
const ROLE_RANK: Record<Role, number> = { viewer: 0, admin: 1, owner: 2 };

export function hasRole(role: Role, min: Role): boolean {
  return ROLE_RANK[role] >= ROLE_RANK[min];
}
