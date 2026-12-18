// @vitest-environment node
import { afterEach, describe, expect, it, vi } from "vitest"

const inviteCheckMock = vi.hoisted(() => vi.fn())
const inviteAcceptMock = vi.hoisted(() => vi.fn())
vi.mock("@/lib/server/accounts", () => ({
  inviteCheck: inviteCheckMock,
  inviteAccept: inviteAcceptMock,
}))
vi.mock("next/headers", () => ({
  headers: async () => new Headers({ "x-forwarded-for": "203.0.113.7, 10.0.0.1" }),
}))

import { acceptInvite, checkInvite } from "./actions"

const TOKEN = "t".repeat(43)

afterEach(() => vi.resetAllMocks())

describe("invite actions", () => {
  it("check passes the token and the client address", async () => {
    inviteCheckMock.mockResolvedValue({ kind: "valid", username: "cnew", displayName: "Carla" })
    expect(await checkInvite(TOKEN)).toEqual({
      kind: "valid",
      username: "cnew",
      displayName: "Carla",
    })
    expect(inviteCheckMock).toHaveBeenCalledWith(TOKEN, "203.0.113.7")
  })

  it.each([undefined, "", 42, "t".repeat(257)])(
    "answers invalid for an unusable token without calling the backend (%s)",
    async (token) => {
      expect(await checkInvite(token)).toEqual({ kind: "invalid" })
      expect(await acceptInvite(token, "violet tractor sundial meadow")).toEqual({
        kind: "invalid",
      })
      expect(inviteCheckMock).not.toHaveBeenCalled()
      expect(inviteAcceptMock).not.toHaveBeenCalled()
    }
  )

  it("accept passes token, password and the client address", async () => {
    inviteAcceptMock.mockResolvedValue({ kind: "accepted" })
    expect(await acceptInvite(TOKEN, "violet tractor sundial meadow")).toEqual({
      kind: "accepted",
    })
    expect(inviteAcceptMock).toHaveBeenCalledWith(
      TOKEN,
      "violet tractor sundial meadow",
      "203.0.113.7"
    )
  })

  it("refuses an empty or huge password before the backend", async () => {
    expect(await acceptInvite(TOKEN, "")).toMatchObject({ kind: "weak", reason: "too_short" })
    expect(await acceptInvite(TOKEN, "x".repeat(513))).toMatchObject({
      kind: "weak",
      reason: "too_long",
    })
    expect(inviteAcceptMock).not.toHaveBeenCalled()
  })
})
