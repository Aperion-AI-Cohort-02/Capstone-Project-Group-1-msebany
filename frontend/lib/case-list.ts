import type { CaseListParams } from "@/hooks/use-cases"

/**
 * The dashboard's state lives in the URL (shareable, survives a reload): status, route, risk,
 * sort, order, page and the top bar's search q. These helpers read and change it.
 */

export type SortKey = NonNullable<CaseListParams["sort"]>
export type SortOrder = NonNullable<CaseListParams["order"]>
export type RouteFilter = NonNullable<CaseListParams["route"]>
export type RiskFilter = NonNullable<CaseListParams["risk"]>

export const SORT_KEYS: readonly SortKey[] = ["updated", "case", "status", "route", "risk"]
export const ROUTE_FILTERS: readonly RouteFilter[] = [
  "expedited",
  "standard",
  "request_documents",
  "not_eligible",
]
export const RISK_FILTERS: readonly RiskFilter[] = ["high", "medium", "low"]

/** cases.status values (service/cases.py) with the words a reviewer uses. */
export const CASE_STATUSES = [
  "awaiting_approval",
  "running",
  "new",
  "saved",
  "changes_requested",
  "rejected",
  "finished",
  "error",
] as const
export type CaseStatus = (typeof CASE_STATUSES)[number]

export const CASE_STATUS_LABELS: Record<CaseStatus, string> = {
  awaiting_approval: "Awaiting review",
  running: "Preparing",
  new: "Not started",
  saved: "Approved",
  changes_requested: "Changes requested",
  rejected: "Rejected",
  finished: "Finished",
  error: "Stopped",
}

export const RISK_LABELS: Record<RiskFilter, string> = {
  high: "High",
  medium: "Medium",
  low: "Low",
}

function one(params: URLSearchParams, key: string): string | undefined {
  const v = params.get(key)?.trim()
  return v ? v : undefined
}

function pick<T extends string>(value: string | undefined, allowed: readonly T[]): T | undefined {
  return allowed.includes(value as T) ? (value as T) : undefined
}

/** The API query for the URL; unknown values are dropped rather than sent (the API would 422). */
export function listParamsFromSearch(params: URLSearchParams): CaseListParams {
  const out: CaseListParams = {}
  const status = pick(one(params, "status"), CASE_STATUSES)
  const route = pick(one(params, "route"), ROUTE_FILTERS)
  const risk = pick(one(params, "risk"), RISK_FILTERS)
  const sort = pick(one(params, "sort"), SORT_KEYS)
  const order = pick(one(params, "order"), ["asc", "desc"] as const)
  const q = one(params, "q")?.slice(0, 64)
  const page = Number(one(params, "page"))
  if (status) out.status = status
  if (route) out.route = route
  if (risk) out.risk = risk
  if (q) out.q = q
  if (sort && sort !== "updated") out.sort = sort
  if (order && order !== "desc") out.order = order
  if (Number.isInteger(page) && page > 1 && page <= 10_000) out.page = page
  return out
}

/** True when a filter or search narrows the list (for the "no match" empty state). */
export function isFiltered(params: CaseListParams): boolean {
  return !!(params.status || params.route || params.risk || params.q)
}

/**
 * The URL after a change. Any change but paging goes back to page 1; null/"" removes a key.
 */
export function withParams(
  current: URLSearchParams,
  changes: Record<string, string | number | null | undefined>
): string {
  const next = new URLSearchParams(current)
  for (const [key, value] of Object.entries(changes)) {
    if (value == null || value === "") next.delete(key)
    else next.set(key, String(value))
  }
  if (!("page" in changes)) next.delete("page")
  const s = next.toString()
  return s ? `/?${s}` : "/"
}

/** Clicking a column header: a new column starts in its natural order, the same one flips. */
export function nextSort(
  params: CaseListParams,
  key: SortKey
): { sort: SortKey | null; order: SortOrder | null } {
  const current = params.sort ?? "updated"
  const order = params.order ?? "desc"
  if (current === key) {
    const flipped: SortOrder = order === "desc" ? "asc" : "desc"
    return { sort: key === "updated" ? null : key, order: flipped === "desc" ? null : flipped }
  }
  // Text columns read A→Z first; time, route urgency and risk score read highest first.
  const natural: SortOrder = key === "case" || key === "status" ? "asc" : "desc"
  return { sort: key === "updated" ? null : key, order: natural === "desc" ? null : natural }
}

export function ariaSort(
  params: CaseListParams,
  key: SortKey
): "ascending" | "descending" | "none" {
  if ((params.sort ?? "updated") !== key) return "none"
  return (params.order ?? "desc") === "asc" ? "ascending" : "descending"
}

const UNITS: [Intl.RelativeTimeFormatUnit, number][] = [
  ["year", 365 * 24 * 3600],
  ["month", 30 * 24 * 3600],
  ["week", 7 * 24 * 3600],
  ["day", 24 * 3600],
  ["hour", 3600],
  ["minute", 60],
]

/** "2 minutes ago", "yesterday"; under a minute is "just now". */
export function relativeTime(date: Date, now: Date = new Date()): string {
  const seconds = Math.round((date.getTime() - now.getTime()) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 60) return "just now"
  const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" })
  for (const [unit, size] of UNITS) {
    if (abs >= size) return rtf.format(Math.trunc(seconds / size), unit)
  }
  return "just now"
}
