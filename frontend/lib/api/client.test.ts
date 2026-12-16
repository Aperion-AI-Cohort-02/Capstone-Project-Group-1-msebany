import { afterEach, describe, expect, it, vi } from "vitest"

import { api, ApiError, toApiError, unwrap } from "./client"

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
