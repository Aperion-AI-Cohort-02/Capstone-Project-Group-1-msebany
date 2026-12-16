import { QueryClientProvider } from "@tanstack/react-query"
import { renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { makeQueryClient } from "@/components/features/QueryProvider"
import { ApiError } from "@/lib/api/client"
import { EVALUATION_FIXTURE } from "@/lib/test/evaluation-fixture"

import { useEvaluationSummary } from "./use-evaluation"

let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

function Wrapper({ children }: { children: ReactNode }) {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

describe("useEvaluationSummary", () => {
  it("reads /api/evaluation/summary", async () => {
    fetchMock.mockResolvedValue(Response.json(EVALUATION_FIXTURE))
    const { result } = renderHook(() => useEvaluationSummary(), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(new URL(fetchMock.mock.calls[0]![0].url).pathname).toBe("/api/evaluation/summary")
    expect(result.current.data?.route_misses).toHaveLength(2)
  })

  it("surfaces backend errors as ApiError", async () => {
    fetchMock.mockResolvedValue(
      Response.json({ error: { code: "unavailable", message: "Down" } }, { status: 503 })
    )
    const { result } = renderHook(() => useEvaluationSummary(), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error).toBeInstanceOf(ApiError)
    expect((result.current.error as ApiError).code).toBe("unavailable")
  })
})
