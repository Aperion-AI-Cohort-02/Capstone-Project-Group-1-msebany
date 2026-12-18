import type { AuditEvent } from "@/lib/api/client"
import type { operations } from "@/lib/api/schema"

/** Audit actions in words (src/priorauth/accounts/audit.py DETAIL_KEYS). */
export const AUDIT_ACTION_LABELS: Record<string, string> = {
  "auth.login_succeeded": "Signed in",
  "auth.login_failed": "Sign-in failed",
  "auth.locked": "Locked after failed sign-ins",
  "auth.password_changed": "Password changed",
  "auth.password_reset_requested": "Reset link sent",
  "auth.password_reset_completed": "Password reset",
  "auth.session_revoked": "Signed out everywhere",
  "case.created": "Created case",
  "case.run_started": "Started preparation",
  "case.decided": "Decided case",
  "case.chat_asked": "Asked the reviewer chat",
  "case.packet_downloaded": "Downloaded packet",
  "user.created": "Account created",
  "user.imported": "Account imported",
  "user.invited": "Invited",
  "user.invite_resent": "New invite link",
  "user.invite_accepted": "Accepted the invite",
  "user.role_changed": "Role changed",
  "user.disabled": "Disabled",
  "user.enabled": "Enabled",
  "user.unlocked": "Unlocked",
  "user.deleted": "Account deleted",
  "user.profile_updated": "Profile updated",
  "access.denied": "Access refused",
  "audit.exported": "Exported the audit log",
}

/** The detail keys each action may carry: a copy of the backend's allow-list
 * (accounts/audit.DETAIL_KEYS). The screen shows these keys only, whatever else a row holds. */
export const AUDIT_DETAIL_KEYS: Record<string, readonly string[]> = {
  "auth.login_succeeded": [],
  "auth.login_failed": ["reason"],
  "auth.locked": ["minutes"],
  "auth.session_revoked": ["reason"],
  "auth.password_changed": [],
  "auth.password_reset_requested": ["ttl_minutes"],
  "auth.password_reset_completed": [],
  "user.invited": ["role", "ttl_hours"],
  "user.invite_resent": ["ttl_hours"],
  "user.invite_accepted": [],
  "user.imported": ["role"],
  "user.created": ["role"],
  "user.role_changed": ["from", "to"],
  "user.disabled": [],
  "user.enabled": [],
  "user.unlocked": [],
  "user.deleted": ["approvals"],
  "user.profile_updated": ["fields"],
  "case.created": ["source", "documents"],
  "case.run_started": [],
  "case.decided": ["decision"],
  "case.chat_asked": [],
  "case.packet_downloaded": [],
  "access.denied": ["permission", "method", "path"],
  "audit.exported": ["rows"],
}

const DETAIL_LABELS: Record<string, string> = {
  reason: "Reason",
  minutes: "Locked for (minutes)",
  ttl_minutes: "Link valid for (minutes)",
  ttl_hours: "Link valid for (hours)",
  role: "Role",
  from: "From",
  to: "To",
  approvals: "Approvals made",
  fields: "Fields",
  source: "Source",
  documents: "Documents",
  decision: "Decision",
  permission: "Permission",
  method: "Method",
  path: "Path",
  rows: "Rows",
}

const REASON_LABELS: Record<string, string> = {
  unknown_user: "unknown user",
  wrong_password: "wrong password",
  wrong_current_password: "wrong current password",
  locked: "account locked",
  not_active: "account not active",
  account_changed: "account changed",
  self: "by the person",
  admin: "by an admin",
}

export const OUTCOME_LABELS: Record<AuditEvent["outcome"], string> = {
  success: "Success",
  failure: "Failure",
  denied: "Refused",
}

export function auditActionLabel(action: string): string {
  return AUDIT_ACTION_LABELS[action] ?? action.replace(/[._]/g, " ")
}

function words(value: unknown): string {
  if (Array.isArray(value)) return value.map(words).join(", ")
  return String(value).replace(/_/g, " ")
}

/** The row's allow-listed details as [label, value] pairs, in the allow-list's order. Any
 * other key, and every key of an action not in the list, is left out. */
export function auditDetails(event: Pick<AuditEvent, "action" | "details">): [string, string][] {
  const allowed = AUDIT_DETAIL_KEYS[event.action] ?? []
  const details = event.details ?? {}
  return allowed
    .filter((key) => details[key] !== undefined && details[key] !== null)
    .map((key) => {
      const value = details[key]
      const shown = key === "reason" ? (REASON_LABELS[String(value)] ?? words(value)) : words(value)
      return [DETAIL_LABELS[key] ?? key, shown]
    })
}

/** The action in words with its main fact: "Role changed: reviewer → viewer", "Decided case:
 * approved", "Sign-in failed (unknown user)", "Invited as reviewer". Allow-listed keys only. */
export function auditEventLabel(event: Pick<AuditEvent, "action" | "details">): string {
  const label = auditActionLabel(event.action)
  const allowed = new Set(AUDIT_DETAIL_KEYS[event.action] ?? [])
  const d = (key: string): string | null => {
    const v = allowed.has(key) ? event.details?.[key] : undefined
    return v === undefined || v === null || v === "" ? null : words(v)
  }
  switch (event.action) {
    case "user.role_changed": {
      const from = d("from")
      const to = d("to")
      return from && to ? `${label}: ${from} → ${to}` : to ? `${label}: ${to}` : label
    }
    case "case.decided":
      return d("decision") ? `${label}: ${d("decision")}` : label
    case "auth.login_failed":
    case "auth.session_revoked": {
      const reason = allowed.has("reason") ? event.details?.reason : undefined
      if (typeof reason !== "string" || !reason) return label
      return `${label} (${REASON_LABELS[reason] ?? words(reason)})`
    }
    case "user.invited":
    case "user.created":
    case "user.imported":
      return d("role") ? `${label} as ${d("role")}` : label
    case "audit.exported":
      return d("rows") ? `${label} (${d("rows")} ${d("rows") === "1" ? "row" : "rows"})` : label
    default:
      return label
  }
}

/** One line for the user page's recent activity, e.g. "Decided case: approved case_7cba" or
 * "Role changed: reviewer → viewer by admin1". `userId` is the person the page is about. */
export function activityLine(event: AuditEvent, userId: string): string {
  const label = auditEventLabel(event)
  if (event.target_type === "case" && event.target_label) return `${label} ${event.target_label}`
  if (event.actor_id && event.actor_id !== userId && event.actor_username) {
    return `${label} by ${event.actor_username}`
  }
  return label
}

// --- the audit log screen's filters (URL <-> API query) -------------------------------------

export const AUDIT_PAGE_SIZE = 50

export type AuditQuery = NonNullable<operations["get_audit_admin_audit_get"]["parameters"]["query"]>

/** The screen's filters as they appear in the URL. Dates are days (yyyy-mm-dd) in the
 * browser's time zone; `to` includes its whole day. */
export type AuditFilters = {
  from?: string
  to?: string
  actor?: string
  action?: string
  target?: string
  user?: string
  page?: number
}

const DAY = /^(\d{4})-(\d{2})-(\d{2})$/

function day(value: string | null): string | undefined {
  const m = value ? DAY.exec(value) : null
  if (!m) return undefined
  const d = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]))
  return d.getMonth() === Number(m[2]) - 1 ? value! : undefined // 2026-02-31 is no day
}

function text(value: string | null, max: number): string | undefined {
  const t = (value ?? "").trim()
  return t ? t.slice(0, max) : undefined
}

/** Reads the filters from the URL; anything malformed is dropped. */
export function auditFiltersFromSearch(search: URLSearchParams): AuditFilters {
  const page = Number(search.get("page"))
  return {
    from: day(search.get("from")),
    to: day(search.get("to")),
    actor: text(search.get("actor"), 64),
    action: text(search.get("action"), 64),
    target: text(search.get("target"), 100),
    user: text(search.get("user"), 64),
    page: Number.isInteger(page) && page > 1 ? page : undefined,
  }
}

export function isAuditFiltered(filters: AuditFilters): boolean {
  return !!(
    filters.from ||
    filters.to ||
    filters.actor ||
    filters.action ||
    filters.target ||
    filters.user
  )
}

/** Local midnight at the start of `yyyy-mm-dd`, plus `addDays`, as an ISO time (UTC). */
export function localDayStart(value: string, addDays = 0): string {
  const [y, m, d] = value.split("-").map(Number)
  return new Date(y!, m! - 1, d! + addDays).toISOString()
}

/** The filters as GET /admin/audit query parameters. `from` starts at the local midnight of
 * its day; `to` ends at the next local midnight (the API's `to` is exclusive). */
export function auditFiltersToQuery(filters: AuditFilters): AuditQuery {
  const query: AuditQuery = {}
  if (filters.from) query.from = localDayStart(filters.from)
  if (filters.to) query.to = localDayStart(filters.to, 1)
  if (filters.actor) query.actor = filters.actor
  if (filters.action) query.action = filters.action
  if (filters.target) query.target = filters.target
  if (filters.user) query.user = filters.user
  query.offset = ((filters.page ?? 1) - 1) * AUDIT_PAGE_SIZE
  query.limit = AUDIT_PAGE_SIZE
  return query
}

/** The CSV download for the same filters. No paging: the export has every matching row (up
 * to the API's 10 000). */
export function auditCsvHref(filters: AuditFilters): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(auditFiltersToQuery(filters))) {
    if (key !== "offset" && key !== "limit" && value != null) params.set(key, String(value))
  }
  const s = params.toString()
  return s ? `/api/admin/audit.csv?${s}` : "/api/admin/audit.csv"
}

/** The audit page URL after `changes` (null or "" removes a filter). Any change but a page
 * change goes back to the first page. */
export function auditHref(
  current: URLSearchParams,
  changes: Partial<Record<keyof AuditFilters, string | number | null>>
): string {
  const next = new URLSearchParams(current)
  for (const [key, value] of Object.entries(changes)) {
    if (value == null || value === "" || (key === "page" && Number(value) <= 1)) next.delete(key)
    else next.set(key, String(value))
  }
  if (!("page" in changes)) next.delete("page")
  const s = next.toString()
  return s ? `/admin/audit?${s}` : "/admin/audit"
}

/** The link from a user's page to everything they did and everything done to their account. */
export function userAuditHref(userId: string): string {
  return `/admin/audit?${new URLSearchParams({ user: userId })}`
}

// --- times in the browser's zone ----------------------------------------------------------

/** "Europe/Berlin": the zone the screen's times are shown in. */
export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"
}

/** "17 Dec 2026, 09:14" in the browser's zone (or `timeZone`). */
export function formatAuditTime(iso: string, timeZone?: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone })
}

/** "17 Dec 2026, 09:14:03 CET": with seconds and the zone's short name, for the details. */
export function formatAuditTimeLong(iso: string, timeZone?: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    timeZoneName: "short",
    timeZone,
  })
}
