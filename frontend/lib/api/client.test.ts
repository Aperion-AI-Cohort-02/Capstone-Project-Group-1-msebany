import { afterEach, describe, expect, it, vi } from "vitest"

import {
  api,
  ApiError,
  apiFetch,
  isSessionEnded,
  onSessionEnded,
  toApiError,
  unwrap,
} from "./client"

afterEach(() => vi.unstubAllGlobals())

function stubFetch(response: Response) {
  const fetchMock = vi.fn<(input: Request) => Promise<Response>>(async () => response)
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

describe("api client", () => {
  it("calls the same-origin /api proxy, never the backend directly", async () => {
    const fetchMock = stubFetch(
      Response.json({ items: [], page: 1, page_size: 20, total: 0 }, { status: 200 })
    )
    const result = await api.GET("/cases", { params: { query: { page: 2 } } })
    const request = fetchMock.mock.calls[0]![0]
    const url = new URL(request.url)
    expect(url.origin).toBe(window.location.origin)
    expect(url.pathname).toBe("/api/cases")
    expect(url.searchParams.get("page")).toBe("2")
    expect(request.headers.get("x-api-key")).toBeNull()
    expect(unwrap(result).total).toBe(0)
  })

  it("turns the backend error envelope into an ApiError", async () => {
    stubFetch(
      Response.json(
        { error: { code: "case_not_found", message: "No case with this id." } },
        { status: 404 }
      )
    )
    const result = await api.GET("/cases/{case_id}", { params: { path: { case_id: "x" } } })
    expect(() => unwrap(result)).toThrow(ApiError)
    try {
      unwrap(result)
    } catch (e) {
      expect(e).toMatchObject({ status: 404, code: "case_not_found" })
    }
  })
})

describe("toApiError", () => {
  it("falls back to a generic message for bodies without the envelope", () => {
    const err = toApiError(new Response(null, { status: 502 }), "<html>")
    expect(err).toMatchObject({ status: 502, code: "http_error" })
    expect(err.message).toContain("502")
  })
})

describe("ended sessions", () => {
  const envelope = (code: string, status = 401) =>
    Response.json({ error: { code, message: "x" } }, { status })

  it("knows the two 401 codes that mean the session is over", () => {
    expect(isSessionEnded(new ApiError(401, "session_revoked", "x"))).toBe(true)
    expect(isSessionEnded(new ApiError(401, "not_signed_in", "x"))).toBe(true)
    expect(isSessionEnded(new ApiError(401, "invalid_api_key", "x"))).toBe(false)
    expect(isSessionEnded(new ApiError(403, "forbidden", "x"))).toBe(false)
    expect(isSessionEnded(new Error("session_revoked"))).toBe(false)
  })

  it.each(["session_revoked", "not_signed_in"])(
    "calls the handler for a 401 %s and still returns the response",
    async (code) => {
      stubFetch(envelope(code))
      const handler = vi.fn()
      const off = onSessionEnded(handler)
      const result = await api.GET("/cases", {})
      off()
      expect(handler).toHaveBeenCalledOnce()
      expect(() => unwrap(result)).toThrow(ApiError)
      expect((result.error as { error: { code: string } }).error.code).toBe(code)
    }
  )

  it.each([
    ["another 401", () => envelope("invalid_api_key")],
    ["a 403", () => envelope("forbidden", 403)],
    ["a 401 without the envelope", () => new Response("nope", { status: 401 })],
    ["a success", () => Response.json({ ok: true })],
  ])("ignores %s", async (_label, make) => {
    stubFetch(make())
    const handler = vi.fn()
    const off = onSessionEnded(handler)
    await apiFetch("/api/uploads", { method: "POST" })
    off()
    expect(handler).not.toHaveBeenCalled()
  })

  it("stops calling a removed handler", async () => {
    const handler = vi.fn()
    onSessionEnded(handler)()
    stubFetch(envelope("session_revoked"))
    await apiFetch("/api/cases")
    expect(handler).not.toHaveBeenCalled()
  })
})
