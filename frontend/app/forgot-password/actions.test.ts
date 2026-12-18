// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest"

const passwordForgotMock = vi.hoisted(() => vi.fn())
vi.mock("@/lib/server/accounts", () => ({ passwordForgot: passwordForgotMock }))
vi.mock("next/headers", () => ({
  headers: async () => new Headers({ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }),
}))

import { requestPasswordReset } from "./actions"

afterEach(() => vi.resetAllMocks())

describe("requestPasswordReset", () => {
  it("passes the trimmed input and the client address", async () => {
    passwordForgotMock.mockResolvedValue({ kind: "sent" })
    expect(await requestPasswordReset("  vera@example.org ")).toEqual({ kind: "sent" })
    expect(passwordForgotMock).toHaveBeenCalledWith("vera@example.org", "203.0.113.7")
  })

  it("passes on rate_limited and unavailable", async () => {
    passwordForgotMock.mockResolvedValue({ kind: "rate_limited" })
    expect(await requestPasswordReset("vera")).toEqual({ kind: "rate_limited" })
  })

  it.each([undefined, 42, "", "   ", "x".repeat(255)])(
    "answers sent without calling the backend for unusable input (%s)",
    async (typed) => {
      expect(await requestPasswordReset(typed)).toEqual({ kind: "sent" })
      expect(passwordForgotMock).not.toHaveBeenCalled()
    }
  )
})
