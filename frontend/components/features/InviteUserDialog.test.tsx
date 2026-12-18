import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { InviteUserDialog } from "@/components/features/InviteUserDialog"
import { adminUser } from "@/lib/test/admin-fixtures"
import { apiError, json, renderAsAdmin, routeFetch, type FetchMock } from "@/lib/test/admin-render"
import { seriousAxeViolations } from "@/lib/test/axe"

let fetchMock: FetchMock
beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

async function fillIn(username = "cnew") {
  await userEvent.click(screen.getByRole("button", { name: "Invite user" }))
  const dialog = screen.getByRole("dialog", { name: "Invite a user" })
  await userEvent.type(within(dialog).getByLabelText("Display name"), "Carla New")
  await userEvent.type(within(dialog).getByLabelText("Username"), username)
  await userEvent.type(within(dialog).getByLabelText("Email"), "carla@example.org")
  await userEvent.selectOptions(within(dialog).getByLabelText("Role"), "viewer")
  return dialog
}

describe("InviteUserDialog", () => {
  it("checks the fields before sending anything", async () => {
    const { baseElement } = renderAsAdmin(<InviteUserDialog />)
    await userEvent.click(screen.getByRole("button", { name: "Invite user" }))
    const dialog = screen.getByRole("dialog", { name: "Invite a user" })
    await userEvent.type(within(dialog).getByLabelText("Username"), "carla new")
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invite" }))
    expect(await within(dialog).findByText(/no spaces/)).toBeInTheDocument()
    expect(within(dialog).getByText(/Enter the person's name/)).toBeInTheDocument()
    expect(within(dialog).getByText(/Enter the email address/)).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()
    expect(await seriousAxeViolations(baseElement)).toEqual([])
  })

  it("invites, then shows the one-time link with a Copy button", async () => {
    const user = adminUser({
      id: "u-cnew",
      username: "cnew",
      display_name: "Carla New",
      role: "viewer",
      status: "invited",
      invite_expires_at: "2026-12-20T10:15:00Z",
    })
    routeFetch(fetchMock, {
      "POST /admin/users": () =>
        json({ user, invite_url: "https://app.example/invite#t=abc", email_sent: true }, 201),
    })
    renderAsAdmin(<InviteUserDialog />)
    const dialog = await fillIn()
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invite" }))

    const created = await screen.findByRole("dialog", { name: "Invite created" })
    expect(await fetchMock.mock.calls[0]![0].json()).toEqual({
      display_name: "Carla New",
      username: "cnew",
      email: "carla@example.org",
      role: "viewer",
    })
    expect(
      within(created).getByText(/We emailed the invite link to Carla New \(cnew\)/)
    ).toBeInTheDocument()
    expect(within(created).getByLabelText("One-time link")).toHaveValue(
      "https://app.example/invite#t=abc"
    )
    expect(within(created).getByRole("button", { name: "Copy link" })).toBeInTheDocument()
  })

  it("puts a taken username under its field", async () => {
    routeFetch(fetchMock, {
      "POST /admin/users": () => apiError(409, "username_taken", "This username is taken."),
    })
    renderAsAdmin(<InviteUserDialog />)
    const dialog = await fillIn("reviewer1")
    await userEvent.click(within(dialog).getByRole("button", { name: "Send invite" }))
    await waitFor(() =>
      expect(within(dialog).getByLabelText("Username")).toHaveAttribute("aria-invalid", "true")
    )
    expect(within(dialog).getByText("This username is taken. Choose another.")).toBeInTheDocument()
  })
})
