import { describe, expect, it } from "vitest"

import type { AuditEvent } from "@/lib/api/client"
import {
  activityLine,
  AUDIT_ACTION_LABELS,
  AUDIT_DETAIL_KEYS,
  auditCsvHref,
  auditDetails,
  auditEventLabel,
  auditFiltersFromSearch,
  auditFiltersToQuery,
  auditHref,
  formatAuditTime,
  formatAuditTimeLong,
  localDayStart,
  userAuditHref,
} from "@/lib/audit-labels"

const event = (over: Partial<AuditEvent> = {}): AuditEvent => ({
  id: 1,
  at: "2026-12-17T09:14:00Z",
  actor_id: "u-admin",
  actor_username: "admin1",
  action: "auth.login_succeeded",
  target_type: "user",
  target_id: "u-reviewer1",
  target_label: "reviewer1",
  outcome: "success",
  ip: null,
  user_agent: null,
  details: {},
  ...over,
})

describe("auditEventLabel", () => {
  it.each([
    ["user.role_changed", { from: "reviewer", to: "viewer" }, "Role changed: reviewer → viewer"],
    ["user.role_changed", {}, "Role changed"],
    ["case.decided", { decision: "approved" }, "Decided case: approved"],
    ["case.decided", { decision: "request_changes" }, "Decided case: request changes"],
    ["auth.login_failed", { reason: "unknown_user" }, "Sign-in failed (unknown user)"],
    ["auth.login_failed", { reason: "wrong_password" }, "Sign-in failed (wrong password)"],
    ["auth.session_revoked", { reason: "admin" }, "Signed out everywhere (by an admin)"],
    ["user.invited", { role: "reviewer", ttl_hours: 72 }, "Invited as reviewer"],
    ["audit.exported", { rows: 120 }, "Exported the audit log (120 rows)"],
    ["audit.exported", { rows: 1 }, "Exported the audit log (1 row)"],
    ["access.denied", { permission: "audit:read" }, "Access refused"],
    ["auth.login_succeeded", {}, "Signed in"],
    ["some.new_action", {}, "some new action"],
  ])("%s %j → %s", (action, details, label) => {
    expect(auditEventLabel({ action, details })).toBe(label)
  })

  it("never shows a detail that is not on the action's allow-list", () => {
    expect(
      auditEventLabel({ action: "case.decided", details: { note: "clinical text", decision: 1 } })
    ).toBe("Decided case: 1")
    expect(auditEventLabel({ action: "auth.login_succeeded", details: { reason: "secret" } })).toBe(
      "Signed in"
    )
  })
})

describe("auditDetails", () => {
  it("lists only allow-listed keys, with names in words", () => {
    expect(
      auditDetails({
        action: "user.role_changed",
        details: { to: "viewer", from: "reviewer", password: "hunter2", token: "t" },
      })
    ).toEqual([
      ["From", "reviewer"],
      ["To", "viewer"],
    ])
    expect(
      auditDetails({ action: "user.profile_updated", details: { fields: ["display_name"] } })
    ).toEqual([["Fields", "display name"]])
    expect(auditDetails({ action: "auth.login_failed", details: { reason: "locked" } })).toEqual([
      ["Reason", "account locked"],
    ])
  })

  it("shows nothing for an action it does not know", () => {
    expect(auditDetails({ action: "made.up", details: { anything: "x" } })).toEqual([])
  })

  it("has a label and an allow-list entry for every action", () => {
    expect(Object.keys(AUDIT_DETAIL_KEYS).sort()).toEqual(Object.keys(AUDIT_ACTION_LABELS).sort())
  })
})

describe("activityLine", () => {
  it("names the case, or who acted on the person", () => {
    expect(
      activityLine(
        event({
          action: "case.decided",
          actor_id: "u-reviewer1",
          target_type: "case",
          target_label: "case_7cba",
          details: { decision: "approved" },
        }),
        "u-reviewer1"
      )
    ).toBe("Decided case: approved case_7cba")
    expect(
      activityLine(
        event({ action: "user.role_changed", details: { from: "reviewer", to: "viewer" } }),
        "u-reviewer1"
      )
    ).toBe("Role changed: reviewer → viewer by admin1")
  })
})

describe("filters", () => {
  it("reads the URL and drops what is malformed", () => {
    const search = new URLSearchParams(
      "from=2026-12-10&to=2026-02-31&actor=%20admin1%20&action=user.disabled&target=&user=u-1&page=3"
    )
    expect(auditFiltersFromSearch(search)).toEqual({
      from: "2026-12-10",
      to: undefined,
      actor: "admin1",
      action: "user.disabled",
      target: undefined,
      user: "u-1",
      page: 3,
    })
    expect(auditFiltersFromSearch(new URLSearchParams("from=yesterday&page=0")).from).toBe(
      undefined
    )
    expect(auditFiltersFromSearch(new URLSearchParams("page=-2")).page).toBe(undefined)
  })

  it("turns days into local midnights, `to` through the end of its day", () => {
    const query = auditFiltersToQuery({
      from: "2026-12-10",
      to: "2026-12-17",
      actor: "admin1",
      action: "user.disabled",
      target: "carla",
      page: 2,
    })
    expect(query).toEqual({
      from: new Date(2026, 11, 10).toISOString(),
      to: new Date(2026, 11, 18).toISOString(),
      actor: "admin1",
      action: "user.disabled",
      target: "carla",
      offset: 50,
      limit: 50,
    })
    expect(auditFiltersToQuery({})).toEqual({ offset: 0, limit: 50 })
    // The month rolls over: 31 Dec + 1 day is 1 Jan.
    expect(localDayStart("2026-12-31", 1)).toBe(new Date(2027, 0, 1).toISOString())
  })

  it("exports the same filters without paging", () => {
    expect(auditCsvHref({})).toBe("/api/admin/audit.csv")
    const href = new URL(auditCsvHref({ user: "u-1", action: "user.deleted", page: 4 }), "http://x")
    expect(href.pathname).toBe("/api/admin/audit.csv")
    expect(Object.fromEntries(href.searchParams)).toEqual({
      user: "u-1",
      action: "user.deleted",
    })
  })

  it("builds page URLs: a filter change goes back to page 1", () => {
    const current = new URLSearchParams("actor=admin1&page=3")
    expect(auditHref(current, { action: "user.disabled" })).toBe(
      "/admin/audit?actor=admin1&action=user.disabled"
    )
    expect(auditHref(current, { page: 4 })).toBe("/admin/audit?actor=admin1&page=4")
    expect(auditHref(current, { page: 1 })).toBe("/admin/audit?actor=admin1")
    expect(auditHref(current, { actor: null })).toBe("/admin/audit")
    expect(userAuditHref("u 1")).toBe("/admin/audit?user=u+1")
  })
})

describe("times", () => {
  it("shows times in the given zone", () => {
    expect(formatAuditTime("2026-12-17T09:14:00Z", "UTC")).toBe("17 Dec 2026, 09:14")
    expect(formatAuditTime("2026-12-17T09:14:00Z", "America/New_York")).toBe("17 Dec 2026, 04:14")
    expect(formatAuditTimeLong("2026-12-17T09:14:03Z", "UTC")).toMatch(/17 Dec 2026.*09:14:03 UTC/)
    expect(formatAuditTime("not a time")).toBe("not a time")
  })
})
