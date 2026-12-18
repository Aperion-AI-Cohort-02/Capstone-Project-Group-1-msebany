import type { AdminUser, UserStatus } from "@/lib/api/client"
import type { Role } from "@/lib/auth/roles"

/** Labels and rules for the admin users screens (Reviewer Accounts Guide ch. 4 and 5). The
 * server enforces every rule again; these only decide which actions to offer. */

export const ROLE_LABELS: Record<Role, string> = {
  admin: "Admin",
  reviewer: "Reviewer",
  viewer: "Viewer",
}

export const ROLE_HINTS: Record<Role, string> = {
  admin: "Everything a reviewer can do, plus manage users and read the audit log.",
  reviewer: "Create cases, run preparation, approve, reject or request changes.",
  viewer: "Read cases, packets and the evaluation. Cannot create, run or decide.",
}

export const USER_STATUS_LABELS: Record<UserStatus, string> = {
  invited: "Invited",
  active: "Active",
  disabled: "Disabled",
  deleted: "Deleted",
}

/** The status filter: one choice, sent as one or more ?status= values. Deleted accounts are
 * hidden unless the choice includes them. */
export const STATUS_FILTERS = {
  current: { label: "Active and invited", statuses: ["active", "invited"] },
  active: { label: "Active", statuses: ["active"] },
  invited: { label: "Invited", statuses: ["invited"] },
  disabled: { label: "Disabled", statuses: ["disabled"] },
  deleted: { label: "Deleted", statuses: ["deleted"] },
  all: { label: "All, with deleted", statuses: ["active", "invited", "disabled", "deleted"] },
} as const satisfies Record<string, { label: string; statuses: UserStatus[] }>

export type StatusFilter = keyof typeof STATUS_FILTERS
export const DEFAULT_STATUS_FILTER: StatusFilter = "current"

/** An account action the admin area offers (delete and role have their own dialogs). */
export type AccountAction =
  "invite" | "password-reset" | "unlock" | "sign-out" | "disable" | "enable" | "delete"

/** Actions that would act on the admin's own account: the server refuses them
 * (cannot_change_self), so they are not offered. */
const NOT_ON_SELF: ReadonlySet<AccountAction> = new Set(["sign-out", "disable", "delete"])

/** The actions that fit the person's status (the server's allowed moves). */
export function availableActions(user: AdminUser, isSelf: boolean): AccountAction[] {
  const byStatus: Record<UserStatus, AccountAction[]> = {
    invited: ["invite", "delete"],
    active: [
      "password-reset",
      ...(user.locked || user.failed_attempts > 0 ? (["unlock"] as const) : []),
      "sign-out",
      "disable",
      "delete",
    ],
    disabled: ["enable", "delete"],
    deleted: [],
  }
  return byStatus[user.status].filter((a) => !(isSelf && NOT_ON_SELF.has(a)))
}

/** Whether the role select is offered: not for one's own account, not for a deleted one. */
export function canChangeRole(user: AdminUser, isSelf: boolean): boolean {
  return !isSelf && user.status !== "deleted"
}

/** "Carla New (cnew)": how dialogs name the person. */
export function personName(user: Pick<AdminUser, "display_name" | "username">): string {
  return user.display_name && user.display_name !== user.username
    ? `${user.display_name} (${user.username})`
    : user.username
}

/** Dates in the admin area: "17 Dec 2026, 09:12" (en-GB, local time). */
export function formatDateTime(iso: string | null | undefined): string | null {
  if (!iso) return null
  const d = new Date(iso)
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" })
}

export function formatDate(iso: string | null | undefined): string | null {
  if (!iso) return null
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { dateStyle: "medium" })
}

/** "expires in 2 days" / "expired" for an invite link. */
export function inviteExpiry(iso: string | null | undefined, now = new Date()): string | null {
  if (!iso) return null
  const ms = new Date(iso).getTime() - now.getTime()
  if (Number.isNaN(ms)) return null
  if (ms <= 0) return "link expired"
  const hours = Math.round(ms / 3_600_000)
  if (hours < 24) return hours <= 1 ? "expires within an hour" : `expires in ${hours} h`
  const days = Math.round(hours / 24)
  return days === 1 ? "expires in 1 day" : `expires in ${days} days`
}

/** A heading for a refused admin action; the server's message (plain words) follows it. */
export function refusalTitle(code: string): string {
  switch (code) {
    case "last_admin":
      return "There must always be one active admin."
    case "cannot_change_self":
      return "You cannot do this to your own account."
    case "invalid_state":
      return "This account's status does not allow that."
    case "username_taken":
      return "That username is taken."
    case "email_taken":
      return "That email address is already used."
    case "confirm_mismatch":
      return "The username does not match."
    case "user_not_found":
      return "This user no longer exists."
    case "forbidden":
      return "Your role does not allow this."
    case "rate_limited":
      return "Too many changes in a short time."
    default:
      return "The change was not saved."
  }
}
