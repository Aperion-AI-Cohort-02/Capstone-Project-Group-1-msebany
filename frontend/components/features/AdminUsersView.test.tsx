import { act, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AdminUsersView } from "@/components/features/AdminUsersView"
import { ADMIN_USERS } from "@/lib/test/admin-fixtures"
import {
  apiError,
  renderAsAdmin,
  routeFetch,
  userList,
  type FetchMock,
} from "@/lib/test/admin-render"
import { seriousAxeViolations } from "@/lib/test/axe"

let fetchMock: FetchMock
beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

const NOW = new Date("2026-12-18T10:00:00Z")
const listUrls = () =>
  fetchMock.mock.calls.map(([r]) => new URL(r.url)).filter((u) => u.pathname === "/api/admin/users")

describe("AdminUsersView", () => {
  it("lists people with role and status as icon + text, active and invited by default", async () => {
    routeFetch(fetchMock, { "GET /admin/users": () => userList(ADMIN_USERS) })
    const { container } = renderAsAdmin(<AdminUsersView now={NOW} />)
    const table = await screen.findByRole("table", { name: "Users" })
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(5))
    expect(listUrls()[0]!.searchParams.getAll("status")).toEqual(["active", "invited"])
    const carla = within(table).getByRole("row", { name: /Carla New/ })
    expect(within(carla).getByText("Invited")).toBeInTheDocument()
    expect(within(carla).getByText("expires in 2 days")).toBeInTheDocument()
    expect(within(table).getByRole("link", { name: /B\. Admin \(you\)/ })).toHaveAttribute(
      "href",
      "/admin/users/admin-id"
    )
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("searches after a pause, and filters by role and status", async () => {
    routeFetch(fetchMock, { "GET /admin/users": () => userList(ADMIN_USERS) })
    renderAsAdmin(<AdminUsersView now={NOW} />)
    await screen.findByRole("table", { name: "Users" })
    await userEvent.type(screen.getByLabelText("Search"), "carla")
    await waitFor(() => expect(listUrls().at(-1)!.searchParams.get("q")).toBe("carla"))
    // one request for the whole word, not one per letter
    expect(listUrls().filter((u) => u.searchParams.get("q")?.startsWith("c")).length).toBe(1)

    await userEvent.selectOptions(screen.getByLabelText("Role"), "viewer")
    await userEvent.selectOptions(screen.getByLabelText("Status"), "all")
    await waitFor(() => {
      const url = listUrls().at(-1)!
      expect(url.searchParams.get("role")).toBe("viewer")
      expect(url.searchParams.getAll("status")).toEqual([
        "active",
        "invited",
        "disabled",
        "deleted",
      ])
    })
  })

  it("says when nothing matches and clears the filters", async () => {
    routeFetch(fetchMock, { "GET /admin/users": () => userList([]) })
    renderAsAdmin(<AdminUsersView now={NOW} />)
    await act(async () => {
      await userEvent.selectOptions(screen.getByLabelText("Role"), "viewer")
    })
    expect(await screen.findByRole("heading", { name: "No users match" })).toBeInTheDocument()
    await userEvent.click(screen.getByRole("button", { name: "Clear the filters" }))
    expect(screen.getByLabelText("Role")).toHaveValue("")
  })

  it("explains a failed load and retries", async () => {
    routeFetch(fetchMock, {
      "GET /admin/users": () =>
        apiError(503, "database_not_configured", "DATABASE_URL is not set."),
    })
    renderAsAdmin(<AdminUsersView now={NOW} />)
    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("Could not load the users.")
    routeFetch(fetchMock, { "GET /admin/users": () => userList(ADMIN_USERS) })
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }))
    expect(await screen.findByRole("table", { name: "Users" })).toBeInTheDocument()
  })

  it("offers no sign-out, disable or delete on the admin's own row", async () => {
    routeFetch(fetchMock, { "GET /admin/users": () => userList(ADMIN_USERS) })
    renderAsAdmin(<AdminUsersView now={NOW} />)
    await userEvent.click(await screen.findByRole("button", { name: "Actions for B. Admin" }))
    const menu = await screen.findByRole("menu")
    const items = within(menu)
      .getAllByRole("menuitem")
      .map((i) => i.textContent)
    expect(items).toEqual(["Open", "Send reset link…"])
  })

  it("opens a confirm dialog naming the person from the row menu", async () => {
    routeFetch(fetchMock, { "GET /admin/users": () => userList(ADMIN_USERS) })
    renderAsAdmin(<AdminUsersView now={NOW} />)
    await userEvent.click(await screen.findByRole("button", { name: "Actions for A. Reviewer" }))
    await userEvent.click(await screen.findByRole("menuitem", { name: "Disable…" }))
    expect(
      await screen.findByRole("dialog", { name: "Disable A. Reviewer (reviewer1)?" })
    ).toBeInTheDocument()
  })
})
