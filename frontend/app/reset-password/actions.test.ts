// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest"

const resetCheckMock = vi.hoisted(() => vi.fn())
const resetAcceptMock = vi.hoisted(() => vi.fn())
vi.mock("@/lib/server/accounts", () => ({
  resetCheck: resetCheckMock,
  resetAccept: resetAcceptMock,
}))
vi.mock("next/headers", () => ({
  headers: async () => new Headers({ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }),
}))

import { checkResetLink, resetPassword } from "./actions"

const TOKEN = "t".repeat(43)

afterEach(() => vi.resetAllMocks())

describe("reset password actions", () => {
  it("check passes the token and the client address", async () => {
    resetCheckMock.mockResolvedValue({ kind: "valid", username: "vera", displayName: "Vera" })
    expect(await checkResetLink(TOKEN)).toEqual({
      kind: "valid",
      username: "vera",
      displayName: "Vera",
    })
    expect(resetCheckMock).toHaveBeenCalledWith(TOKEN, "203.0.113.7")
  })

  it.each([undefined, "", 42, "t".repeat(257)])(
    "answers invalid for an unusable token without calling the backend (%s)",
    async (token) => {
      expect(await checkResetLink(token)).toEqual({ kind: "invalid" })
      expect(await resetPassword(token, "violet tractor sundial meadow")).toEqual({
        kind: "invalid",
      })
      expect(resetCheckMock).not.toHaveBeenCalled()
      expect(resetAcceptMock).not.toHaveBeenCalled()
    }
  )

  it("accept passes token, password and the client address", async () => {
    resetAcceptMock.mockResolvedValue({ kind: "accepted" })
    expect(await resetPassword(TOKEN, "violet tractor sundial meadow")).toEqual({
      kind: "accepted",
    })
    expect(resetAcceptMock).toHaveBeenCalledWith(
      TOKEN,
      "violet tractor sundial meadow",
      "203.0.113.7"
    )
  })

  it("refuses an empty or huge password before the backend", async () => {
    expect(await resetPassword(TOKEN, "")).toMatchObject({ kind: "weak", reason: "too_short" })
    expect(await resetPassword(TOKEN, "x".repeat(513))).toMatchObject({
      kind: "weak",
      reason: "too_long",
    })
    expect(resetAcceptMock).not.toHaveBeenCalled()
  })
})
