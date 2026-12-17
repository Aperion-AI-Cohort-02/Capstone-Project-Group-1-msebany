// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { backendLogin, BackendSignInError, checkSession } from "@/lib/server/accounts"
import { clientIp } from "@/lib/server/backend"

const KEY = "test-backend-key-0123456789"
const ENV = {
  BACKEND_URL: "http://backend.test:8080/",
  BACKEND_API_KEY: KEY,
} as unknown as NodeJS.ProcessEnv

const USER = {
  id: "u_1",
  username: "reviewer1",
  display_name: "Rae Viewer",
  role: "reviewer",
  session_version: 2,
}

let fetchMock: ReturnType<typeof vi.fn<(url: string, init: RequestInit) => Promise<Response>>>

beforeEach(() => {
  fetchMock = vi.fn(async () => Response.json(USER))
  vi.stubGlobal("fetch", fetchMock)
})

afterEach(() => vi.unstubAllGlobals())

const invalid = () =>
  Response.json(
    { error: { code: "invalid_credentials", message: "Username or password is incorrect." } },
    { status: 401 }
  )

describe("backendLogin", () => {
  it("posts the credentials with the API key and the client address", async () => {
    const user = await backendLogin("reviewer1", "a long passphrase", "203.0.113.7", ENV)
    expect(user).toEqual({
      id: "u_1",
      username: "reviewer1",
      displayName: "Rae Viewer",
      role: "reviewer",
      sessionVersion: 2,
    })
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe("http://backend.test:8080/internal/auth/login")
    expect(init.method).toBe("POST")
    const headers = new Headers(init.headers)
    expect(headers.get("x-api-key")).toBe(KEY)
    expect(headers.get("x-client-ip")).toBe("203.0.113.7")
    expect(JSON.parse(init.body as string)).toEqual({
      username: "reviewer1",
      password: "a long passphrase",
    })
  })

  it("returns null for the backend's one 401 (wrong password, locked, disabled, unknown)", async () => {
    fetchMock.mockResolvedValue(invalid())
    expect(await backendLogin("reviewer1", "wrong", "127.0.0.1", ENV)).toBeNull()
  })

  it.each([
    ["rate limited", () => Promise.resolve(new Response("", { status: 429 }))],
    ["server error", () => Promise.resolve(new Response("", { status: 500 }))],
    ["unreachable", () => Promise.reject(new TypeError("fetch failed"))],
    ["a malformed answer", () => Promise.resolve(Response.json({ id: "u_1" }))],
  ])("throws when it cannot decide (%s)", async (_label, answer) => {
    fetchMock.mockImplementation(answer)
    await expect(backendLogin("reviewer1", "pw", "127.0.0.1", ENV)).rejects.toBeInstanceOf(
      BackendSignInError
    )
  })

  it("throws without calling anything when the backend is not configured", async () => {
    await expect(
      backendLogin("a", "b", "127.0.0.1", {} as unknown as NodeJS.ProcessEnv)
    ).rejects.toThrow(BackendSignInError)
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it("never puts the password in the error", async () => {
    fetchMock.mockResolvedValue(new Response("", { status: 500 }))
    const error = await backendLogin("reviewer1", "s3cret-pass", "127.0.0.1", ENV).catch((e) => e)
    expect(String(error)).not.toContain("s3cret-pass")
  })
})

describe("checkSession", () => {
  it("sends the user id and version and returns the fresh role and name", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ role: "viewer", display_name: "Rae", username: "reviewer1" })
    )
    expect(await checkSession("u_1", 2, ENV)).toEqual({
      kind: "active",
      role: "viewer",
      displayName: "Rae",
      username: "reviewer1",
    })
    const [url, init] = fetchMock.mock.calls[0]!
    expect(url).toBe("http://backend.test:8080/internal/auth/session")
    expect(new Headers(init.headers).get("x-api-key")).toBe(KEY)
    expect(JSON.parse(init.body as string)).toEqual({ user_id: "u_1", session_version: 2 })
  })

  it("reports a 401 as revoked", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ error: { code: "session_revoked", message: "x" } }, { status: 401 })
    )
    expect(await checkSession("u_1", 2, ENV)).toEqual({ kind: "revoked" })
  })

  it.each([
    ["server error", () => Promise.resolve(new Response("", { status: 503 }))],
    ["unreachable", () => Promise.reject(new TypeError("fetch failed"))],
    ["a malformed answer", () => Promise.resolve(Response.json({ role: 1 }))],
  ])("reports %s as unavailable", async (_label, answer) => {
    fetchMock.mockImplementation(answer)
    expect(await checkSession("u_1", 2, ENV)).toEqual({ kind: "unavailable" })
  })
})

describe("clientIp", () => {
  it("takes the first x-forwarded-for address", () => {
    expect(clientIp(new Headers({ "x-forwarded-for": " 203.0.113.7 , 10.0.0.1" }))).toBe(
      "203.0.113.7"
    )
  })

  it("falls back to loopback when missing, empty or too long", () => {
    expect(clientIp(new Headers())).toBe("127.0.0.1")
    expect(clientIp(undefined)).toBe("127.0.0.1")
    expect(clientIp(new Headers({ "x-forwarded-for": "" }))).toBe("127.0.0.1")
    expect(clientIp(new Headers({ "x-forwarded-for": "x".repeat(65) }))).toBe("127.0.0.1")
  })
})
