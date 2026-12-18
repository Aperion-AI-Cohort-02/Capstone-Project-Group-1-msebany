import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"

import { seriousAxeViolations } from "@/lib/test/axe"

const requestMock = vi.hoisted(() => vi.fn())
vi.mock("@/app/forgot-password/actions", () => ({ requestPasswordReset: requestMock }))

import {
  FORGOT_RATE_LIMITED,
  FORGOT_SENT,
  FORGOT_UNAVAILABLE,
  ForgotPasswordForm,
  NO_EMAIL_HINT,
} from "./ForgotPasswordForm"

afterEach(() => vi.resetAllMocks())

async function submit(typed: string) {
  const user = userEvent.setup()
  if (typed) await user.type(screen.getByLabelText("Username or email"), typed)
  await user.click(screen.getByRole("button", { name: "Send reset link" }))
}

describe("ForgotPasswordForm", () => {
  it("shows the form, the no-email hint and a way back, without axe violations", async () => {
    const { container } = render(<ForgotPasswordForm />)
    expect(screen.getByText(NO_EMAIL_HINT)).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Back to sign in" })).toHaveAttribute("href", "/login")
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("asks for a username or email before sending", async () => {
    render(<ForgotPasswordForm />)
    await submit("")
    expect(await screen.findByText("Enter your username or email.")).toBeInTheDocument()
    expect(requestMock).not.toHaveBeenCalled()
  })

  it("gives the same answer for every input and never says whether an account exists", async () => {
    requestMock.mockResolvedValue({ kind: "sent" })
    const { container, unmount } = render(<ForgotPasswordForm />)
    await submit("vera@example.org")
    const answer = (await screen.findByRole("status")).textContent
    expect(answer).toContain(FORGOT_SENT)
    expect(answer).not.toContain("vera")
    expect(requestMock).toHaveBeenCalledWith("vera@example.org")
    expect(screen.getByText(NO_EMAIL_HINT)).toBeInTheDocument()
    expect(await seriousAxeViolations(container)).toEqual([])
    unmount()

    render(<ForgotPasswordForm />)
    await submit("nobody")
    expect((await screen.findByRole("status")).textContent).toBe(answer)
  })

  it.each([
    ["rate_limited", FORGOT_RATE_LIMITED],
    ["unavailable", FORGOT_UNAVAILABLE],
  ])("shows an error and keeps the form when %s", async (kind, message) => {
    requestMock.mockResolvedValue({ kind })
    render(<ForgotPasswordForm />)
    await submit("vera")
    expect(await screen.findByRole("alert")).toHaveTextContent(message)
    expect(screen.getByLabelText("Username or email")).toHaveValue("vera")
  })

  it("says unavailable when the action throws", async () => {
    requestMock.mockRejectedValue(new Error("network"))
    render(<ForgotPasswordForm />)
    await submit("vera")
    expect(await screen.findByRole("alert")).toHaveTextContent(FORGOT_UNAVAILABLE)
  })
})
