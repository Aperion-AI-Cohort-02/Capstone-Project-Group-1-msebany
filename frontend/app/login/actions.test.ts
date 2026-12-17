// @vitest-environment node
import { CallbackRouteError, CredentialsSignin } from "@auth/core/errors"
import { afterEach, describe, expect, it, vi } from "vitest"

const signInMock = vi.hoisted(() => vi.fn())
vi.mock("@/auth", () => ({ signIn: signInMock }))
// next-auth's entry does not load under Vitest; it re-exports these classes from @auth/core.
vi.mock("next-auth", async () => ({ AuthError: (await import("@auth/core/errors")).AuthError }))

import { login } from "./actions"

const VALUES = { username: "reviewer1", password: "pw" }

afterEach(() => {
  signInMock.mockReset()
  vi.unstubAllEnvs()
})

describe("login action", () => {
  it.each(["demo", "backend"])(
    "maps a refused sign-in (AUTH_SOURCE=%s) to the same message as before",
    async (source) => {
      vi.stubEnv("AUTH_SOURCE", source)
      signInMock.mockRejectedValue(new CredentialsSignin())
      expect(await login(VALUES, null)).toEqual({
        error: "Username or password is incorrect. Check both and try again.",
      })
    }
  )

  it("says sign-in is unavailable when the backend cannot answer, naming what to check", async () => {
    vi.stubEnv("AUTH_SOURCE", "backend")
    signInMock.mockRejectedValue(new CallbackRouteError())
    const result = await login(VALUES, null)
    expect(result?.error).toMatch(/^Sign-in is not available right now\./)
    expect(result?.error).toContain("BACKEND_URL")
    expect(result?.error).not.toContain("DEMO_USERS")
  })

  it("keeps the DEMO_USERS hint for the demo sign-in", async () => {
    signInMock.mockRejectedValue(new CallbackRouteError())
    expect((await login(VALUES, null))?.error).toContain("DEMO_USERS")
  })

  it("passes a safe callback URL and rethrows the success redirect", async () => {
    const redirect = new Error("NEXT_REDIRECT")
    signInMock.mockRejectedValue(redirect)
    await expect(login(VALUES, "//evil.test")).rejects.toBe(redirect)
    expect(signInMock).toHaveBeenCalledWith("credentials", { ...VALUES, redirectTo: "/" })
  })
})
