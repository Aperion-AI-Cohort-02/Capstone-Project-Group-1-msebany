import type { AdminUser } from "@/lib/api/client"

/** Synthetic accounts shaped like GET /admin/users (guide ch. 4 wireframe). No real data. */
export function adminUser(overrides: Partial<AdminUser> = {}): AdminUser {
  return {
    id: "u-reviewer1",
    username: "reviewer1",
    display_name: "A. Reviewer",
    email: "a.reviewer@example.org",
    role: "reviewer",
    status: "active",
    created_at: "2026-12-01T09:00:00Z",
    created_by: "admin-id",
    last_login_at: "2026-12-17T09:12:00Z",
    password_changed_at: "2026-12-05T10:00:00Z",
    failed_attempts: 0,
    locked_until: null,
    locked: false,
    invite_expires_at: null,
    deleted_at: null,
    ...overrides,
  }
}

export const ADMIN_USERS: AdminUser[] = [
  adminUser(),
  adminUser({
    id: "admin-id",
    username: "admin1",
    display_name: "B. Admin",
    role: "admin",
    email: "b.admin@example.org",
  }),
  adminUser({
    id: "u-cnew",
    username: "cnew",
    display_name: "Carla New",
    email: "carla@example.org",
    status: "invited",
    last_login_at: null,
    password_changed_at: null,
    invite_expires_at: "2026-12-20T10:15:00Z",
  }),
  adminUser({
    id: "u-dguest",
    username: "dguest",
    display_name: "D. Guest",
    role: "viewer",
    status: "disabled",
    email: "d.guest@example.org",
  }),
]
