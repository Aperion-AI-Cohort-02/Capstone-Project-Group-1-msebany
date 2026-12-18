import { render, screen, waitFor } from "@testing-library/react"
import { afterEach, describe, expect, it, vi } from "vitest"

import { seriousAxeViolations } from "@/lib/test/axe"

let search = new URLSearchParams()
vi.mock("next/navigation", () => ({ useSearchParams: () => search }))
vi.mock("@/app/login/actions", () => ({ login: vi.fn() }))

import {
  ACCOUNT_READY_MESSAGE,
  LoginForm,
  PASSWORD_CHANGED_MESSAGE,
  SESSION_ENDED_MESSAGE,
} from "./LoginForm"

afterEach(() => {
  search = new URLSearchParams()
})

describe("LoginForm", () => {
  it("says the session has ended for /login?reason=ended", async () => {
    search = new URLSearchParams("reason=ended&callbackUrl=/cases")
    const { container } = render(<LoginForm />)
    const notice = screen.getByRole("status")
    expect(notice).toHaveTextContent("Your session has ended. Please sign in again.")
    expect(SESSION_ENDED_MESSAGE).toBe("Your session has ended. Please sign in again.")
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("shows no notice otherwise", () => {
    search = new URLSearchParams("reason=other")
    render(<LoginForm />)
    expect(screen.queryByRole("status")).toBeNull()
    expect(screen.getByRole("button", { name: "Sign in" })).toBeInTheDocument()
  })

  it("fills in the username and says the account is ready after an accepted invite", async () => {
    search = new URLSearchParams("username=cnew&reason=ready")
    const { container } = render(<LoginForm />)
    expect(screen.getByRole("status")).toHaveTextContent(ACCOUNT_READY_MESSAGE)
    expect(screen.getByLabelText("Username")).toHaveValue("cnew")
    await waitFor(() => expect(screen.getByLabelText("Password")).toHaveFocus())
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("fills in the username and says the password was changed after a reset", async () => {
    search = new URLSearchParams("username=vera&reason=changed")
    const { container } = render(<LoginForm />)
    expect(screen.getByRole("status")).toHaveTextContent(
      "Your password was changed. Sign in with your new password."
    )
    expect(PASSWORD_CHANGED_MESSAGE).toContain("Your password was changed")
    expect(screen.getByLabelText("Username")).toHaveValue("vera")
    await waitFor(() => expect(screen.getByLabelText("Password")).toHaveFocus())
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("ignores reasons that are object keys, not notices", () => {
    search = new URLSearchParams("reason=toString")
    render(<LoginForm />)
    expect(screen.queryByRole("status")).toBeNull()
  })

  it("links to forgot password under the form", () => {
    render(<LoginForm />)
    const link = screen.getByRole("link", { name: "Forgot password?" })
    expect(link).toHaveAttribute("href", "/forgot-password")
    const button = screen.getByRole("button", { name: "Sign in" })
    expect(button.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })
})
