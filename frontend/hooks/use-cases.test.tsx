import { QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import type { ReactNode } from "react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { makeQueryClient, shouldRetry } from "@/components/features/QueryProvider"
import { ApiError, type CaseDetail } from "@/lib/api/client"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"

import {
  caseKeys,
  useApprove,
  useCase,
  useDecision,
  useInjectionFlags,
  useCases,
  useCreateCase,
  packetPdfUrl,
  useDocumentPage,
  usePacket,
  useStartRun,
} from "./use-cases"

type FetchMock = ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>
let fetchMock: FetchMock

function wrapper() {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  const Wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
  return { client, Wrapper }
}

function sseResponse(events: [string, object][], status = 200) {
  const text = events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join("")
  return new Response(text, { status, headers: { "content-type": "text/event-stream" } })
}

const errorJson = (status: number, code: string) =>
  Response.json({ error: { code, message: `msg ${code}` } }, { status })

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const lastRequest = () => fetchMock.mock.calls.at(-1)![0]

describe("useCases / useCase", () => {
  it("lists cases through /api/cases with the filters", async () => {
    fetchMock.mockResolvedValue(Response.json({ items: [], page: 1, page_size: 20, total: 0 }))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useCases({ status: "awaiting_approval", page: 1 }), {
      wrapper: Wrapper,
    })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    const url = new URL(lastRequest().url)
    expect(url.pathname).toBe("/api/cases")
    expect(url.searchParams.get("status")).toBe("awaiting_approval")
  })

  it("does not fetch a case without an id, and fetches it with one", async () => {
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_001" }))
    const { Wrapper } = wrapper()
    const { result, rerender } = renderHook(({ id }) => useCase(id), {
      wrapper: Wrapper,
      initialProps: { id: undefined as string | undefined },
    })
    expect(result.current.fetchStatus).toBe("idle")
    expect(fetchMock).not.toHaveBeenCalled()
    rerender({ id: "case_001" })
    await waitFor(() => expect(result.current.data?.case_id).toBe("case_001"))
    expect(new URL(lastRequest().url).pathname).toBe("/api/cases/case_001")
  })

  it("exposes the backend error as an ApiError", async () => {
    fetchMock.mockResolvedValue(errorJson(404, "case_not_found"))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useCase("nope"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error).toMatchObject({ status: 404, code: "case_not_found" })
  })
})

describe("useDocumentPage", () => {
  const page = { document_id: 3, name: "d3.pdf", page: 2, page_count: 2, lines: [] }

  it("waits for a document id, then fetches the page's lines", async () => {
    fetchMock.mockResolvedValue(Response.json(page))
    const { Wrapper } = wrapper()
    const { result, rerender } = renderHook(
      ({ id }: { id?: number }) => useDocumentPage("case_1", id, 2),
      { wrapper: Wrapper, initialProps: {} }
    )
    expect(fetchMock).not.toHaveBeenCalled()
    rerender({ id: 3 })
    await waitFor(() => expect(result.current.data).toEqual(page))
    const url = new URL(lastRequest().url)
    expect(url.pathname).toBe("/api/cases/case_1/documents/3/text")
    expect(url.searchParams.get("page")).toBe("2")
  })

  it("sends no page for a DOCX", async () => {
    fetchMock.mockResolvedValue(Response.json({ ...page, page: null }))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useDocumentPage("case_1", 4, null), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(new URL(lastRequest().url).searchParams.has("page")).toBe(false)
  })
})

describe("useApprove", () => {
  it("posts the decision and stores the returned case", async () => {
    const detail = { case_id: "case_001", packet_saved: true } as CaseDetail
    fetchMock.mockResolvedValue(Response.json(detail))
    const { Wrapper, client } = wrapper()
    const { result } = renderHook(() => useApprove("case_001"), { wrapper: Wrapper })
    await act(() => result.current.mutateAsync({ decision: "approved", note: null }))
    const request = lastRequest()
    expect(request.method).toBe("POST")
    expect(new URL(request.url).pathname).toBe("/api/cases/case_001/approval")
    expect(await request.json()).toEqual({ decision: "approved", note: null })
    expect(request.headers.get("x-reviewer")).toBeNull()
    expect(client.getQueryData(caseKeys.detail("case_001"))).toEqual(detail)
  })

  it("refetches the packet after a decision", async () => {
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_001" }))
    const { Wrapper, client } = wrapper()
    const invalidate = vi.spyOn(client, "invalidateQueries")
    const { result } = renderHook(() => useApprove("case_001"), { wrapper: Wrapper })
    await act(() => result.current.mutateAsync({ decision: "approved", note: null }))
    expect(invalidate).toHaveBeenCalledWith({ queryKey: caseKeys.packet("case_001") })
  })
})

describe("useDecision (optimistic)", () => {
  const key = caseKeys.detail("case_026")

  it("shows the decision before the server answers, then stores the server's case", async () => {
    let answer!: (r: Response) => void
    fetchMock.mockReturnValue(new Promise<Response>((resolve) => (answer = resolve)))
    const { Wrapper, client } = wrapper()
    client.setQueryData(key, REVIEW_CASE)
    const { result } = renderHook(() => useDecision("case_026"), { wrapper: Wrapper })
    act(() => result.current.mutate({ decision: "rejected", note: "Wrong patient" }))

    await waitFor(() => expect(client.getQueryData<CaseDetail>(key)?.status).toBe("rejected"))
    const optimistic = client.getQueryData<CaseDetail>(key)!
    expect(optimistic.waiting_for_approval).toBe(false)
    expect(optimistic.approval).toMatchObject({ decision: "rejected", note: "Wrong patient" })

    const server = { ...REVIEW_CASE, status: "rejected", waiting_for_approval: false }
    answer(Response.json(server))
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(client.getQueryData(key)).toEqual(server)
  })

  it("puts the case back when the request fails", async () => {
    fetchMock.mockResolvedValue(errorJson(409, "not_waiting_for_approval"))
    const { Wrapper, client } = wrapper()
    client.setQueryData(key, REVIEW_CASE)
    const { result } = renderHook(() => useDecision("case_026"), { wrapper: Wrapper })
    await act(async () => {
      await expect(
        result.current.mutateAsync({ decision: "approved", note: null })
      ).rejects.toThrow(ApiError)
    })
    expect(client.getQueryData(key)).toEqual(REVIEW_CASE)
    await waitFor(() => expect(result.current.error?.code).toBe("not_waiting_for_approval"))
  })

  it("is the same hook as useApprove", () => {
    expect(useApprove).toBe(useDecision)
  })
})

describe("useInjectionFlags", () => {
  it("reads the case's flags through the proxy", async () => {
    const body = { case_id: "case_026", checked: 4, unread: 0, flags: [] }
    fetchMock.mockResolvedValue(Response.json(body))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useInjectionFlags("case_026"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isSuccess).toBe(true))
    expect(new URL(lastRequest().url).pathname).toBe("/api/cases/case_026/injection-flags")
    expect(result.current.data).toEqual(body)
  })
})

describe("usePacket", () => {
  it("fetches the approved packet", async () => {
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_001", route: "standard" }))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => usePacket("case_001"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.data?.route).toBe("standard"))
    expect(new URL(lastRequest().url).pathname).toBe("/api/cases/case_001/packet")
  })

  it("exposes 404 before approval as an ApiError", async () => {
    fetchMock.mockResolvedValue(errorJson(404, "packet_not_found"))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => usePacket("case_001"), { wrapper: Wrapper })
    await waitFor(() => expect(result.current.isError).toBe(true))
    expect(result.current.error).toMatchObject({ status: 404, code: "packet_not_found" })
  })

  it("builds the PDF link through the /api proxy", () => {
    expect(packetPdfUrl("case 1")).toBe("/api/cases/case%201/packet.pdf")
  })
})

describe("useStartRun", () => {
  it("follows the run's events until the approval gate", async () => {
    fetchMock.mockResolvedValue(
      sseResponse([
        ["run_started", { case_id: "c1", run_id: "r1", trace_url: "https://smith/r1" }],
        ["step_finished", { case_id: "c1", node: "intake" }],
        ["step_finished", { case_id: "c1", node: "readiness" }],
        ["awaiting_approval", { case_id: "c1" }],
      ])
    )
    const { Wrapper, client } = wrapper()
    const invalidate = vi.spyOn(client, "invalidateQueries")
    const { result } = renderHook(() => useStartRun("c1"), { wrapper: Wrapper })
    expect(result.current.status).toBe("idle")
    await act(() => result.current.start())

    expect(new URL(lastRequest().url).pathname).toBe("/api/cases/c1/runs")
    expect(lastRequest().method).toBe("POST")
    expect(result.current.status).toBe("awaiting_approval")
    expect(result.current.traceUrl).toBe("https://smith/r1")
    expect(result.current.events.map((e) => e.type)).toEqual([
      "run_started",
      "step_finished",
      "step_finished",
      "awaiting_approval",
    ])
    expect(invalidate).toHaveBeenCalledWith({ queryKey: caseKeys.detail("c1") })
  })

  it("reports a run already in progress (409)", async () => {
    fetchMock.mockResolvedValue(errorJson(409, "run_in_progress"))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useStartRun("c1"), { wrapper: Wrapper })
    await act(() => result.current.start())
    expect(result.current.status).toBe("error")
    expect(result.current.error).toMatchObject({ status: 409, code: "run_in_progress" })
  })

  it("reports the backend's error event", async () => {
    fetchMock.mockResolvedValue(
      sseResponse([["error", { case_id: "c1", message: "The run failed. You can retry." }]])
    )
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useStartRun("c1"), { wrapper: Wrapper })
    await act(() => result.current.start())
    expect(result.current.status).toBe("error")
    expect(result.current.error?.message).toBe("The run failed. You can retry.")
  })

  it("reports a stream that ends before the run does", async () => {
    fetchMock.mockResolvedValue(
      sseResponse([["run_started", { case_id: "c1", run_id: "r1", trace_url: null }]])
    )
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useStartRun("c1"), { wrapper: Wrapper })
    await act(() => result.current.start())
    expect(result.current.status).toBe("error")
    expect(result.current.error?.code).toBe("stream_ended")
  })
})

describe("shouldRetry", () => {
  it("never retries client errors, retries server errors twice", () => {
    expect(shouldRetry(0, new ApiError(404, "case_not_found", ""))).toBe(false)
    expect(shouldRetry(0, new ApiError(502, "backend_unreachable", ""))).toBe(true)
    expect(shouldRetry(2, new ApiError(502, "backend_unreachable", ""))).toBe(false)
  })
})

describe("useCreateCase", () => {
  it("posts uploaded files and the as-of date to /api/cases and refreshes the list", async () => {
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_041" }, { status: 201 }))
    const { client, Wrapper } = wrapper()
    const invalidate = vi.spyOn(client, "invalidateQueries")
    const { result } = renderHook(() => useCreateCase(), { wrapper: Wrapper })
    let created: { case_id: string } | undefined
    await act(async () => {
      created = await result.current.mutateAsync({
        files: [{ url: "https://x.private.blob.vercel-storage.com/a.pdf", name: "a.pdf" }],
        as_of: "2026-12-01",
      })
    })
    expect(created).toEqual({ case_id: "case_041" })
    const req = lastRequest()
    expect(req.method).toBe("POST")
    expect(new URL(req.url).pathname).toBe("/api/cases")
    expect(await req.json()).toEqual({
      files: [{ url: "https://x.private.blob.vercel-storage.com/a.pdf", name: "a.pdf" }],
      as_of: "2026-12-01",
    })
    expect(invalidate).toHaveBeenCalledWith({ queryKey: caseKeys.lists() })
  })

  it("rejects with the backend's ApiError", async () => {
    fetchMock.mockResolvedValue(errorJson(422, "unknown_sample_case"))
    const { Wrapper } = wrapper()
    const { result } = renderHook(() => useCreateCase(), { wrapper: Wrapper })
    await act(async () => {
      await expect(result.current.mutateAsync({ sample_case: "case_999" })).rejects.toMatchObject({
        status: 422,
        code: "unknown_sample_case",
      })
    })
  })
})
