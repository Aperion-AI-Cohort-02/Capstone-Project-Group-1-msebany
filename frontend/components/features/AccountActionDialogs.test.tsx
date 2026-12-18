import { screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { useState } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { AccountActionDialogs, type ActionTarget } from "@/components/features/AccountActionDialogs"
import { adminUser } from "@/lib/test/admin-fixtures"
import { apiError, json, renderAsAdmin, routeFetch, type FetchMock } from "@/lib/test/admin-render"
import { seriousAxeViolations } from "@/lib/test/axe"

let fetchMock: FetchMock
beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const REVIEWER = adminUser()

function Harness({ initial }: { initial: ActionTarget }) {
  const [target, setTarget] = useState<ActionTarget | null>(initial)
  return <AccountActionDialogs target={target} onClose={() => setTarget(null)} />
}

describe("Delete dialog", () => {
  it("keeps Delete account disabled until the username is typed exactly", async () => {
    routeFetch(fetchMock, {
      "POST /admin/users/u-reviewer1/delete": () => json({ ...REVIEWER, status: "deleted" }),
    })
    const { baseElement } = renderAsAdmin(
      <Harness initial={{ user: REVIEWER, action: "delete" }} />
    )
    const dialog = screen.getByRole("dialog", { name: "Delete A. Reviewer (reviewer1)'s account?" })
    expect(within(dialog).getByText(/reviewer1 \(account closed\)/)).toBeInTheDocument()
    expect(within(dialog).getByText(/use Disable instead/)).toBeInTheDocument()

    const button = within(dialog).getByRole("button", { name: "Delete account" })
    const input = within(dialog).getByLabelText("Type reviewer1 to confirm")
    expect(button).toBeDisabled()
    await userEvent.type(input, "reviewer")
    expect(button).toBeDisabled()
    await userEvent.type(input, "1")
    expect(button).toBeEnabled()
    expect(await seriousAxeViolations(baseElement)).toEqual([])

    await userEvent.click(button)
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument())
    const request = fetchMock.mock.calls.at(-1)![0]
    expect(await request.json()).toEqual({ confirm_username: "reviewer1" })
  })

  it("shows the last-admin refusal in plain words and stays open", async () => {
    const admin = adminUser({
      id: "u-other",
      username: "admin2",
      display_name: "C. Admin",
      role: "admin",
    })
    routeFetch(fetchMock, {
      "POST /admin/users/u-other/delete": () =>
        apiError(
          409,
          "last_admin",
          "This is the last active admin. Make another user an admin first."
        ),
    })
    renderAsAdmin(<Harness initial={{ user: admin, action: "delete" }} />)
    await userEvent.type(screen.getByLabelText("Type admin2 to confirm"), "admin2")
    await userEvent.click(screen.getByRole("button", { name: "Delete account" }))
    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("There must always be one active admin.")
    expect(alert).toHaveTextContent("Make another user an admin first.")
    expect(screen.getByRole("dialog")).toBeInTheDocument()
  })
})

describe("Confirm dialogs", () => {
  it.each([
    ["disable", "Disable A. Reviewer (reviewer1)?", /signed out on every device/],
    ["sign-out", "Sign A. Reviewer (reviewer1) out everywhere?", /signed out on every device/],
    [
      "password-reset",
      "Send A. Reviewer (reviewer1) a password reset link?",
      /expires in 30 minutes/,
    ],
    ["unlock", "Unlock A. Reviewer (reviewer1)?", /sign in again at once/],
  ] as const)("names the person and the effect: %s", (action, title, effect) => {
    renderAsAdmin(<Harness initial={{ user: REVIEWER, action }} />)
    const dialog = screen.getByRole("dialog", { name: title })
    expect(within(dialog).getByText(effect)).toBeInTheDocument()
  })

  it("asks before a role change and says the person signs in again", async () => {
    routeFetch(fetchMock, {
      "POST /admin/users/u-reviewer1/role": () => json({ ...REVIEWER, role: "viewer" }),
    })
    renderAsAdmin(<Harness initial={{ user: REVIEWER, action: "role", role: "viewer" }} />)
    const dialog = screen.getByRole("dialog", { name: "Make A. Reviewer (reviewer1) a viewer?" })
    expect(within(dialog).getByText(/signs in again with the new role/)).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole("button", { name: "Change role" }))
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument())
    expect(await fetchMock.mock.calls.at(-1)![0].json()).toEqual({ role: "viewer" })
  })

  it("sends nothing when cancelled", async () => {
    renderAsAdmin(<Harness initial={{ user: REVIEWER, action: "disable" }} />)
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }))
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it("shows the one-time reset link once, with whether the email went out", async () => {
    routeFetch(fetchMock, {
      "POST /admin/users/u-reviewer1/password-reset": () =>
        json({
          user: REVIEWER,
          reset_url: "https://app.example/reset-password#t=xyz",
          email_sent: false,
        }),
    })
    renderAsAdmin(<Harness initial={{ user: REVIEWER, action: "password-reset" }} />)
    await userEvent.click(screen.getByRole("button", { name: "Send reset link" }))
    const dialog = await screen.findByRole("dialog", { name: "Reset link created" })
    expect(within(dialog).getByLabelText("One-time link")).toHaveValue(
      "https://app.example/reset-password#t=xyz"
    )
    expect(within(dialog).getByText(/No email was sent/)).toBeInTheDocument()
    expect(
      within(dialog).getByText(/shown only now\. Send it only to A\. Reviewer/)
    ).toBeInTheDocument()

    await userEvent.click(within(dialog).getByRole("button", { name: "Done" }))
    expect(screen.queryByDisplayValue(/reset-password#t=/)).not.toBeInTheDocument()
  })
})
