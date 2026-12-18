/**
 * Roles and permissions as the Next.js app sees them. Mirrors ROLE_PERMISSIONS in
 * src/priorauth/api/permissions.py (roles.test.ts reads that file and fails when the two
 * differ). An unknown role may do nothing.
 *
 * The server uses can() for routes that never reach FastAPI (/api/uploads). The UI uses it
 * only to hide controls a role cannot use; FastAPI stays the real gate on every call.
 */

export type Role = "admin" | "reviewer" | "viewer"

export type Permission =
  | "cases:read"
  | "cases:create"
  | "runs:start"
  | "cases:decide"
  | "chat:ask"
  | "feedback:send"
  | "packet:read"
  | "evaluation:read"
  | "account:self"
  | "users:read"
  | "users:manage"
  | "audit:read"

const VIEWER: readonly Permission[] = [
  "cases:read",
  "packet:read",
  "evaluation:read",
  "account:self",
]
const REVIEWER: readonly Permission[] = [
  ...VIEWER,
  "cases:create",
  "runs:start",
  "cases:decide",
  "chat:ask",
  "feedback:send",
]
const ADMIN: readonly Permission[] = [...REVIEWER, "users:read", "users:manage", "audit:read"]

export const ROLE_PERMISSIONS: Readonly<Record<Role, ReadonlySet<Permission>>> = {
  admin: new Set(ADMIN),
  reviewer: new Set(REVIEWER),
  viewer: new Set(VIEWER),
}

export const ROLES: readonly Role[] = ["admin", "reviewer", "viewer"]

export function isRole(value: unknown): value is Role {
  return typeof value === "string" && (ROLES as readonly string[]).includes(value)
}

/** Whether the role has the permission; an unknown or missing role has none. */
export function can(role: string | null | undefined, permission: Permission): boolean {
  return isRole(role) && ROLE_PERMISSIONS[role].has(permission)
}

/** cases:create (admin and reviewer; not viewer). */
export function canCreateCases(role: string | null | undefined): boolean {
  return can(role, "cases:create")
}
