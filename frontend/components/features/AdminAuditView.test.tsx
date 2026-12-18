import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AdminAuditView } from "@/components/features/AdminAuditView"
import type { AuditEvent } from "@/lib/api/client"
import { adminUser } from "@/lib/test/admin-fixtures"
import { apiError, json, renderAsAdmin, routeFetch, type FetchMock } from "@/lib/test/admin-render"
import { seriousAxeViolations } from "@/lib/test/axe"

const replace = vi.hoisted(() => vi.fn())
let search = new URLSearchParams()
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => search,
}))

let fetchMock: FetchMock
beforeEach(() => {
  search = new URLSearchParams()
  replace.mockReset()
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const event = (over: Partial<AuditEvent>): AuditEvent => ({
  id: 1,
  at: "2026-12-17T09:14:00Z",
  actor_id: "admin-id",
  actor_username: "admin1",
  action: "auth.login_succeeded",
  target_type: "user",
  target_id: "u-reviewer1",
  target_label: "reviewer1",
  outcome: "success",
  ip: "203.0.113.7",
  user_agent: "Mozilla/5.0 Test",
  details: {},
  ...over,
})

const EVENTS: AuditEvent[] = [
  event({
    id: 4,
    action: "user.role_changed",
    details: { from: "reviewer", to: "viewer", password: "must-not-show" },
  }),
  event({
    id: 3,
    at: "2026-12-17T09:12:00Z",
    actor_id: "u-reviewer1",
    actor_username: "reviewer1",
  }),
  event({
    id: 2,
    at: "2026-12-17T09:03:00Z",
    actor_id: null,
    actor_username: null,
    action: "auth.login_failed",
    target_type: null,
    target_id: null,
    target_label: null,
    outcome: "failure",
    ip: "192.0.2.80",
    details: { reason: "unknown_user" },
  }),
  event({
    id: 1,
    at: "2026-12-16T15:02:00Z",
    actor_id: "u-reviewer1",
    actor_username: "reviewer1",
    action: "case.decided",
    target_type: "case",
    target_id: "case_7cba",
    target_label: "case_7cba",
    details: { decision: "approved" },
  }),
]

const page = (items: AuditEvent[], total = items.length, offset = 0) =>
  json({ items, total, offset, limit: 50 })
const auditUrls = () =>
  fetchMock.mock.calls.map(([r]) => new URL(r.url)).filter((u) => u.pathname === "/api/admin/audit")

describe("AdminAuditView", () => {
  it("lists entries newest first, in words, with times in the given zone", async () => {
    routeFetch(fetchMock, { "GET /admin/audit": () => page(EVENTS) })
    const { container } = renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    const table = await screen.findByRole("table", { name: "Audit log" })
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(5))
    expect(within(table).getByRole("columnheader", { name: /Time \(UTC\)/ })).toBeInTheDocument()
    const rows = within(table).getAllByRole("row").slice(1)
    expect(rows[0]).toHaveTextContent("17 Dec 2026, 09:14")
    expect(rows[0]).toHaveTextContent("Role changed: reviewer → viewer")
    expect(rows[0]).not.toHaveTextContent("must-not-show")
    expect(rows[2]).toHaveTextContent("Sign-in failed (unknown user)")
    expect(rows[2]).toHaveTextContent("Failure")
    expect(rows[3]).toHaveTextContent("Decided case: approved")
    expect(within(rows[3]!).getByRole("link", { name: "case_7cba" })).toHaveAttribute(
      "href",
      "/cases/case_7cba"
    )
    expect(within(rows[0]!).getByRole("link", { name: "reviewer1" })).toHaveAttribute(
      "href",
      "/admin/users/u-reviewer1"
    )
    expect(screen.getByText("4 entries")).toBeInTheDocument()
    expect(Object.fromEntries(auditUrls()[0]!.searchParams)).toEqual({ offset: "0", limit: "50" })
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("sends the URL's filters to the API and the export link", async () => {
    search = new URLSearchParams("from=2026-12-10&to=2026-12-17&action=user.disabled&page=2")
    routeFetch(fetchMock, { "GET /admin/audit": () => page([], 60, 50) })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    await waitFor(() => expect(auditUrls()).toHaveLength(1))
    expect(Object.fromEntries(auditUrls()[0]!.searchParams)).toEqual({
      from: new Date(2026, 11, 10).toISOString(),
      to: new Date(2026, 11, 18).toISOString(),
      action: "user.disabled",
      offset: "50",
      limit: "50",
    })
    const exportLink = screen.getByRole("link", { name: "Export CSV" })
    const href = new URL(exportLink.getAttribute("href")!, "http://x")
    expect(href.pathname).toBe("/api/admin/audit.csv")
    expect(Object.fromEntries(href.searchParams)).toEqual({
      from: new Date(2026, 11, 10).toISOString(),
      to: new Date(2026, 11, 18).toISOString(),
      action: "user.disabled",
    })
    expect(exportLink).toHaveAttribute("download")
  })

  it("puts each filter change in the URL, starting again at page 1", async () => {
    search = new URLSearchParams("page=3")
    routeFetch(fetchMock, { "GET /admin/audit": () => page(EVENTS, 200, 100) })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    await screen.findByRole("table", { name: "Audit log" })

    await userEvent.selectOptions(screen.getByLabelText("Action"), "user.role_changed")
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?action=user.role_changed", {
      scroll: false,
    })

    await userEvent.type(screen.getByLabelText("Who"), "admin1{Enter}")
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?actor=admin1", { scroll: false })

    await userEvent.type(screen.getByLabelText("Target"), "carla")
    await userEvent.tab()
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?actor=admin1&target=carla", {
      scroll: false,
    })

    // The From field is a native date input: set it like the browser does.
    const from = screen.getByLabelText("From")
    await userEvent.clear(from)
    await userEvent.type(from, "2026-12-10")
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?from=2026-12-10", { scroll: false })

    await userEvent.click(screen.getByRole("button", { name: "Next" }))
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?page=4", { scroll: false })
    await userEvent.click(screen.getByRole("button", { name: "Previous" }))
    expect(replace).toHaveBeenLastCalledWith("/admin/audit?page=2", { scroll: false })
    expect(screen.getByText("Showing 101–150 of 200")).toBeInTheDocument()
  })

  it("warns when To is before From", async () => {
    search = new URLSearchParams("from=2026-12-17&to=2026-12-10")
    routeFetch(fetchMock, { "GET /admin/audit": () => page([]) })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    expect(await screen.findByRole("alert")).toHaveTextContent("“To” is before “From”")
    expect(screen.getByLabelText("To")).toHaveAttribute("aria-invalid", "true")
  })

  it("opens a row's details with allow-listed facts only, and nothing to edit", async () => {
    routeFetch(fetchMock, { "GET /admin/audit": () => page(EVENTS) })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    await userEvent.click(
      await screen.findByRole("button", {
        name: "Role changed: reviewer → viewer, show details",
      })
    )
    const panel = await screen.findByRole("dialog", { name: "Role changed: reviewer → viewer" })
    expect(panel).toHaveTextContent("17 Dec 2026, 09:14:00 UTC")
    expect(panel).toHaveTextContent("admin1 (admin-id)")
    expect(panel).toHaveTextContent("user.role_changed")
    expect(panel).toHaveTextContent("203.0.113.7")
    expect(panel).toHaveTextContent("Mozilla/5.0 Test")
    expect(within(panel).getByText("From").nextSibling).toHaveTextContent("reviewer")
    expect(within(panel).getByText("To").nextSibling).toHaveTextContent("viewer")
    expect(panel).not.toHaveTextContent("must-not-show")
    expect(panel).not.toHaveTextContent(/password/i)
    expect(within(panel).queryByRole("textbox")).not.toBeInTheDocument()
    expect(
      within(panel)
        .getAllByRole("button")
        .map((b) => b.textContent)
    ).toEqual(["Close"])

    await userEvent.keyboard("{Escape}")
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument())
  })

  it("names the person when filtered by one, with a way back to everyone", async () => {
    search = new URLSearchParams("user=u-reviewer1")
    routeFetch(fetchMock, {
      "GET /admin/audit": () => page(EVENTS.slice(1)),
      "GET /admin/users/u-reviewer1": () => json(adminUser()),
    })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    expect(
      await screen.findByText(
        (_, el) => el?.textContent === "Everything done by or to A. Reviewer (reviewer1)"
      )
    ).toBeInTheDocument()
    expect(auditUrls()[0]!.searchParams.get("user")).toBe("u-reviewer1")
    await userEvent.click(screen.getByRole("button", { name: "Show everyone" }))
    expect(replace).toHaveBeenLastCalledWith("/admin/audit", { scroll: false })
  })

  it("says when nothing matches and offers to clear the filters", async () => {
    search = new URLSearchParams("actor=nobody")
    routeFetch(fetchMock, { "GET /admin/audit": () => page([]) })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    expect(await screen.findByText("No entries match")).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Clear the filters" }))
    expect(replace).toHaveBeenLastCalledWith("/admin/audit", { scroll: false })
  })

  it("explains an error and retries", async () => {
    routeFetch(fetchMock, {
      "GET /admin/audit": () =>
        apiError(503, "database_not_configured", "DATABASE_URL is not set."),
    })
    renderAsAdmin(<AdminAuditView timeZone="UTC" />)
    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Could not load the audit log.")
    routeFetch(fetchMock, { "GET /admin/audit": () => page(EVENTS) })
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }))
    expect(await screen.findByRole("table", { name: "Audit log" })).toBeInTheDocument()
  })
})
