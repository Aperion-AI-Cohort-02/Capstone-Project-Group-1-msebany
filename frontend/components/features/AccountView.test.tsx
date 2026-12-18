import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AccountView, WRONG_CURRENT } from "@/components/features/AccountView"
import type { Me } from "@/lib/api/client"
import { apiError, json, renderAsAdmin, routeFetch, type FetchMock } from "@/lib/test/admin-render"
import { seriousAxeViolations } from "@/lib/test/axe"

const { endSession, refreshSession, refresh, toastSuccess } = vi.hoisted(() => ({
  endSession: vi.fn(async () => {}),
  refreshSession: vi.fn(async () => {}),
  refresh: vi.fn(),
  toastSuccess: vi.fn(),
}))
vi.mock("@/app/(app)/actions", () => ({
  endSessionAction: endSession,
  refreshSessionAction: refreshSession,
}))
vi.mock("next/navigation", () => ({ useRouter: () => ({ refresh }) }))
vi.mock("sonner", () => ({ toast: { success: toastSuccess } }))

const ME: Me = {
  id: "u-reviewer1",
  username: "reviewer1",
  display_name: "A. Reviewer",
  email: "a.reviewer@example.org",
  role: "reviewer",
  last_login_at: "2026-12-17T09:12:00Z",
  last_login_ip: "198.51.100.4",
  password_changed_at: null,
}
const CURRENT = "copper kettle harbor evening" // gitleaks:allow (test password)
const NEW = "violet tractor sundial meadow" // gitleaks:allow (test password)

let fetchMock: FetchMock
beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
  vi.clearAllMocks()
})
afterEach(() => vi.unstubAllGlobals())

function lastBody(path: string) {
  const call = fetchMock.mock.calls.findLast(([r]) => new URL(r.url).pathname === `/api${path}`)
  return call![0].json()
}

describe("AccountView", () => {
  it("shows the profile, a password form and the last sign-in, with no a11y problems", async () => {
    routeFetch(fetchMock, { "GET /me": () => json(ME) })
    const { baseElement } = renderAsAdmin(<AccountView />)
    expect(await screen.findByLabelText("Display name")).toHaveValue("A. Reviewer")
    expect(screen.getByText("reviewer1")).toBeInTheDocument()
    expect(screen.getByText("Reviewer")).toBeInTheDocument()
    expect(screen.getByText("a.reviewer@example.org")).toBeInTheDocument()
    expect(screen.getByText(/Ask an administrator to change your username/)).toBeInTheDocument()
    expect(screen.getByText("from 198.51.100.4")).toBeInTheDocument()
    // Username, role and email are not editable: the only text inputs are the name and passwords.
    expect(screen.getAllByRole("textbox")).toHaveLength(1)
    expect(await seriousAxeViolations(baseElement)).toEqual([])
  })

  it("says so in demo mode, where there is no account", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => apiError(409, "account_unavailable", "My account needs sign-in."),
    })
    renderAsAdmin(<AccountView />)
    expect(await screen.findByText("My account is not available here")).toBeInTheDocument()
  })

  it("shows an error with Retry when loading fails", async () => {
    let calls = 0
    routeFetch(fetchMock, {
      "GET /me": () => (++calls === 1 ? apiError(503, "down", "The service is down.") : json(ME)),
    })
    renderAsAdmin(<AccountView />)
    expect(await screen.findByRole("alert")).toHaveTextContent("The service is down.")
    await userEvent.click(screen.getByRole("button", { name: "Retry" }))
    expect(await screen.findByLabelText("Display name")).toBeInTheDocument()
  })
})

describe("Profile", () => {
  it("saves a trimmed name, sends nothing else, and refreshes the session", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/profile": () => json({ ...ME, display_name: "Alex R." }),
    })
    renderAsAdmin(<AccountView />)
    const input = await screen.findByLabelText("Display name")
    await userEvent.clear(input)
    await userEvent.type(input, "  Alex R.  ")
    await userEvent.click(screen.getByRole("button", { name: "Save name" }))
    await waitFor(() => expect(refreshSession).toHaveBeenCalledOnce())
    expect(await lastBody("/me/profile")).toEqual({ display_name: "Alex R." })
    expect(toastSuccess).toHaveBeenCalledWith("Display name saved")
    expect(refresh).toHaveBeenCalled()
  })

  it("refuses an empty name without calling the server", async () => {
    routeFetch(fetchMock, { "GET /me": () => json(ME) })
    renderAsAdmin(<AccountView />)
    const input = await screen.findByLabelText("Display name")
    await userEvent.clear(input)
    await userEvent.type(input, "   ")
    await userEvent.click(screen.getByRole("button", { name: "Save name" }))
    expect(await screen.findByText("Enter the name others see.")).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([r]) => r.method === "POST")).toBe(false)
  })
})

describe("Password", () => {
  async function fill(current: string, next: string, repeat = next) {
    await userEvent.type(await screen.findByLabelText("Current password"), current)
    await userEvent.type(screen.getByLabelText("New password"), next)
    await userEvent.type(screen.getByLabelText("Repeat password"), repeat)
    await userEvent.click(screen.getByRole("button", { name: "Change password" }))
  }

  it("checks that the new passwords match before sending", async () => {
    routeFetch(fetchMock, { "GET /me": () => json(ME) })
    renderAsAdmin(<AccountView />)
    await fill(CURRENT, NEW, `${NEW}x`)
    expect(await screen.findByText("The passwords do not match.")).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([r]) => r.method === "POST")).toBe(false)
  })

  it("changes the password, then signs out (session ended)", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/password": () => new Response(null, { status: 204 }),
    })
    renderAsAdmin(<AccountView />)
    await fill(CURRENT, NEW)
    await waitFor(() => expect(endSession).toHaveBeenCalledOnce())
    expect(await lastBody("/me/password")).toEqual({
      current_password: CURRENT,
      new_password: NEW,
    })
  })

  it("marks a wrong current password and stays signed in", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/password": () => apiError(401, "invalid_credentials", "Incorrect."),
    })
    renderAsAdmin(<AccountView />)
    await fill("not my password", NEW)
    expect(await screen.findByText(WRONG_CURRENT)).toBeInTheDocument()
    expect(screen.getByLabelText("Current password")).toHaveValue("")
    expect(endSession).not.toHaveBeenCalled()
  })

  it("shows the server's weak-password reason on the new password", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/password": () =>
        apiError(
          422,
          "weak_password",
          "This password is too common. Choose a less predictable one."
        ),
    })
    renderAsAdmin(<AccountView />)
    await fill(CURRENT, "password123456789!")
    expect(await screen.findByText(/too common/)).toBeInTheDocument()
    expect(screen.getByLabelText("Repeat password")).toHaveValue("")
    expect(endSession).not.toHaveBeenCalled()
  })
})

describe("Sign out everywhere", () => {
  it("asks first; Cancel changes nothing", async () => {
    routeFetch(fetchMock, { "GET /me": () => json(ME) })
    renderAsAdmin(<AccountView />)
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }))
    const dialog = screen.getByRole("dialog", { name: "Sign out everywhere?" })
    await userEvent.click(within(dialog).getByRole("button", { name: "Cancel" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument())
    expect(fetchMock.mock.calls.some(([r]) => r.method === "POST")).toBe(false)
  })

  it("confirming ends every session and signs out", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/sign-out-everywhere": () => new Response(null, { status: 204 }),
    })
    const { baseElement } = renderAsAdmin(<AccountView />)
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }))
    const dialog = screen.getByRole("dialog", { name: "Sign out everywhere?" })
    expect(await seriousAxeViolations(baseElement)).toEqual([])
    await userEvent.click(within(dialog).getByRole("button", { name: "Sign out everywhere" }))
    await waitFor(() => expect(endSession).toHaveBeenCalledOnce())
  })

  it("shows a refusal in the dialog and stays signed in", async () => {
    routeFetch(fetchMock, {
      "GET /me": () => json(ME),
      "POST /me/sign-out-everywhere": () => apiError(429, "rate_limited", "Too many requests."),
    })
    renderAsAdmin(<AccountView />)
    await userEvent.click(await screen.findByRole("button", { name: "Sign out everywhere" }))
    const dialog = screen.getByRole("dialog", { name: "Sign out everywhere?" })
    await userEvent.click(within(dialog).getByRole("button", { name: "Sign out everywhere" }))
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("Too many requests.")
    expect(endSession).not.toHaveBeenCalled()
  })
})
