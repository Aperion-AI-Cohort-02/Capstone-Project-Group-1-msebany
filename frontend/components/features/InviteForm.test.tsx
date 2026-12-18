import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { seriousAxeViolations } from "@/lib/test/axe"

const replaceMock = vi.hoisted(() => vi.fn())
const checkInviteMock = vi.hoisted(() => vi.fn())
const acceptInviteMock = vi.hoisted(() => vi.fn())
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace: replaceMock }) }))
vi.mock("@/app/invite/actions", () => ({
  checkInvite: checkInviteMock,
  acceptInvite: acceptInviteMock,
}))

import { INVALID_INVITE, InviteForm, RATE_LIMITED, tokenFromHash, UNAVAILABLE } from "./InviteForm"

const TOKEN = "AbC-123_xyz".padEnd(43, "q")
const GOOD = "violet tractor sundial meadow"
const VALID = { kind: "valid", username: "cnew", displayName: "Carla New" }

function openAt(url: string) {
  window.history.replaceState(null, "", url)
}

beforeEach(() => openAt(`/invite#t=${TOKEN}`))
afterEach(() => {
  vi.resetAllMocks()
  openAt("/")
})

async function fill(password: string, confirm = password) {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText("New password"), password)
  await user.type(screen.getByLabelText("Repeat password"), confirm)
  await user.click(screen.getByRole("button", { name: "Create account" }))
}

describe("tokenFromHash", () => {
  it("reads t from the fragment only", () => {
    expect(tokenFromHash(`#t=${TOKEN}`)).toBe(TOKEN)
    expect(tokenFromHash("")).toBeNull()
    expect(tokenFromHash("#t=")).toBeNull()
    expect(tokenFromHash("#other=1")).toBeNull()
  })
})

describe("InviteForm", () => {
  it("checks the token from the fragment and removes it from the address bar", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    const { container } = render(<InviteForm />)
    expect(await screen.findByText(/Welcome,/)).toHaveTextContent(
      "Welcome, Carla New. Your username is cnew."
    )
    expect(checkInviteMock).toHaveBeenCalledWith(TOKEN)
    expect(window.location.hash).toBe("")
    expect(window.location.href).not.toContain(TOKEN)
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("never takes the token from the query string", async () => {
    openAt(`/invite?t=${TOKEN}`)
    render(<InviteForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_INVITE)
    expect(checkInviteMock).not.toHaveBeenCalled()
  })

  it("shows one message for every unusable link, with a way to sign in", async () => {
    checkInviteMock.mockResolvedValue({ kind: "invalid" })
    const { container } = render(<InviteForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_INVITE)
    expect(screen.getByRole("link", { name: "Go to sign in" })).toHaveAttribute("href", "/login")
    expect(screen.queryByLabelText("New password")).toBeNull()
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it.each([
    ["unavailable", UNAVAILABLE],
    ["rate_limited", RATE_LIMITED],
  ])("offers a retry when the check is %s", async (kind, message) => {
    checkInviteMock.mockResolvedValueOnce({ kind }).mockResolvedValueOnce(VALID)
    render(<InviteForm />)
    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByText(/Welcome,/)).toBeInTheDocument()
    expect(checkInviteMock).toHaveBeenLastCalledWith(TOKEN)
  })

  it("shows the rules live as hints", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    render(<InviteForm />)
    const field = await screen.findByLabelText("New password")
    const rules = screen.getByRole("list", { name: "Password rules" })
    expect(rules).toHaveTextContent("15 to 128 characters: not yet")
    await userEvent.setup().type(field, "carla long walk home")
    expect(rules).toHaveTextContent("15 to 128 characters: done")
    expect(rules).toHaveTextContent("Does not contain your username or name: not yet")
  })

  it("refuses mismatched passwords in the browser", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    render(<InviteForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD, `${GOOD}x`)
    expect(await screen.findByText("The passwords do not match.")).toBeInTheDocument()
    expect(acceptInviteMock).not.toHaveBeenCalled()
  })

  it("sends the token and password, then goes to sign in with the username", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    acceptInviteMock.mockResolvedValue({ kind: "accepted" })
    render(<InviteForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    await waitFor(() =>
      expect(replaceMock).toHaveBeenCalledWith("/login?username=cnew&reason=ready")
    )
    expect(acceptInviteMock).toHaveBeenCalledWith(TOKEN, GOOD)
    // Next.js keeps the left page mounted (hidden): the password must not stay in its DOM.
    expect(screen.getByLabelText("New password")).toHaveValue("")
    expect(screen.getByLabelText("Repeat password")).toHaveValue("")
  })

  it("shows the server's reason for a weak password and keeps the form", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    acceptInviteMock.mockResolvedValue({
      kind: "weak",
      reason: "breached",
      message: "This password appears in known data breaches. Choose another one.",
    })
    render(<InviteForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    expect(await screen.findByText(/known data breaches/)).toBeInTheDocument()
    expect(screen.getByLabelText("New password")).toHaveFocus()
    expect(screen.getByLabelText("Repeat password")).toHaveValue("")
    expect(replaceMock).not.toHaveBeenCalled()
  })

  it("switches to the invalid message when the link was used meanwhile", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    acceptInviteMock.mockResolvedValue({ kind: "invalid" })
    render(<InviteForm />)
    await screen.findByLabelText("New password")
    await fill(GOOD)
    expect(await screen.findByRole("alert")).toHaveTextContent(INVALID_INVITE)
  })

  it("says when setting up is not available", async () => {
    checkInviteMock.mockResolvedValue(VALID)
    acceptInviteMock.mockRejectedValue(new Error("network"))
    render(<InviteForm />)
    await screen.findByLabelText("New password")
    await act(() => fill(GOOD))
    expect(await screen.findByRole("alert")).toHaveTextContent(UNAVAILABLE)
    expect(screen.getByLabelText("New password")).toBeInTheDocument()
  })
})
