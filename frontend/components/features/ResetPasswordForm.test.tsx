import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { seriousAxeViolations } from "@/lib/test/axe"

const replaceMock = vi.hoisted(() => vi.fn())
const checkMock = vi.hoisted(() => vi.fn())
const resetMock = vi.hoisted(() => vi.fn())
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: replaceMock }) }))
vi.mock("@/app/reset-password/actions", () => ({
  checkResetLink: checkMock,
  resetPassword: resetMock,
}))

import {
  INVALID_RESET,
  RESET_RATE_LIMITED,
  RESET_UNAVAILABLE,
  ResetPasswordForm,
} from "./ResetPasswordForm"

const TOKEN = "ReS-123_xyz".padEnd(43, "q")
const GOOD = "violet tractor sundial meadow"
const VALID = { kind: "valid", username: "vera", displayName: "Vera Person" }

function openAt(url: string) {
  window.history.replaceState(null, "", url)
}

beforeEach(() => openAt(`/reset-password#t=${TOKEN}`))
afterEach(() => {
  vi.resetAllMocks()
  openAt("/")
})

async function fill(password: string, confirm = password) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText("New password"), password)
  await user.type(screen.getByLabelText("Repeat password"), confirm)
  await user.click(screen.getByRole("button", { name: "Set new password" }))
}

describe("ResetPasswordForm", () => {
  it("checks the token from the fragment and removes it from the address bar", async () => {
    checkMock.mockResolvedValue(VALID)
    const { container } = render(<ResetPasswordForm />)
    expect(await screen.findByText(/Choose a new password for/)).toHaveTextContent(
      "Choose a new password for vera. Every device signed in to this account will be signed out."
    )
    expect(checkMock).toHaveBeenCalledWith(TOKEN)
    expect(window.location.hash).toBe("")
    expect(window.location.href).not.toContain(TOKEN)
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("never takes the token from the query string", async () => {
    openAt(`/reset-password?t=${TOKEN}`)
    render(<ResetPasswordForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_RESET)
    expect(checkMock).not.toHaveBeenCalled()
  })

  it("shows one message for every unusable link, with a way to ask for a new one", async () => {
    checkMock.mockResolvedValue({ kind: "invalid" })
    const { container } = render(<ResetPasswordForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_RESET)
    expect(screen.getByRole("link", { name: "Ask for a new link" })).toHaveAttribute(
      "href",
      "/forgot-password"
    )
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/login")
    expect(screen.queryByLabelText("New password")).toBeNull()
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it.each([
    ["unavailable", RESET_UNAVAILABLE],
    ["rate_limited", RESET_RATE_LIMITED],
  ])("offers a retry when the check is %s", async (kind, message) => {
    checkMock.mockResolvedValueOnce({ kind }).mockResolvedValueOnce(VALID)
    render(<ResetPasswordForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByLabelText("New password")).toBeInTheDocument()
  })

  it("shows the rules live, with the account's username", async () => {
    checkMock.mockResolvedValue(VALID)
    render(<ResetPasswordForm />)
    const field = await screen.findByLabelText("New password")
    const rules = screen.getByRole("list", { name: "Password rules" })
    await userEvent.setup().type(field, "vera walks home at dusk")
    expect(rules).toHaveTextContent("15 to 128 characters: done")
    expect(rules).toHaveTextContent("Does not contain your username or name: not yet")
  })

  it("refuses mismatched passwords in the browser", async () => {
    checkMock.mockResolvedValue(VALID)
    render(<ResetPasswordForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD, `${GOOD}x`)
    expect(await screen.findByText("The passwords do not match.")).toBeInTheDocument()
    expect(resetMock).not.toHaveBeenCalled()
  })

  it("sends the token and password, then goes to sign in saying the password changed", async () => {
    checkMock.mockResolvedValue(VALID)
    resetMock.mockResolvedValue({ kind: "accepted" })
    render(<ResetPasswordForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    await waitFor(() =>
      expect(replaceMock).toHaveBeenCalledWith("/login?username=vera&reason=changed")
    )
    expect(resetMock).toHaveBeenCalledWith(TOKEN, GOOD)
    expect(screen.getByLabelText("New password")).toHaveValue("")
    expect(screen.getByLabelText("Repeat password")).toHaveValue("")
  })

  it("shows the server's reason for a weak password and keeps the form", async () => {
    checkMock.mockResolvedValue(VALID)
    resetMock.mockResolvedValue({
      kind: "weak",
      reason: "common",
      message: "This password is too common. Choose a less predictable one.",
    })
    render(<ResetPasswordForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    expect(await screen.findByText(/too common/)).toBeInTheDocument()
    expect(screen.getByLabelText("New password")).toHaveFocus()
    expect(screen.getByLabelText("Repeat password")).toHaveValue("")
    expect(replaceMock).not.toHaveBeenCalled()
  })

  it("switches to the invalid message when the link was used meanwhile", async () => {
    checkMock.mockResolvedValue(VALID)
    resetMock.mockResolvedValue({ kind: "invalid" })
    render(<ResetPasswordForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_RESET)
  })

  it("says so when saving is not available, and keeps the form", async () => {
    checkMock.mockResolvedValue(VALID)
    resetMock.mockRejectedValue(new Error("network"))
    render(<ResetPasswordForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    expect(await screen.findByRole("alert")).toHaveTextContent(RESET_UNAVAILABLE)
    expect(screen.getByLabelText("New password")).toBeInTheDocument()
  })
})
