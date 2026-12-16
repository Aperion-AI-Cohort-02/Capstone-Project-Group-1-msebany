import { QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { CaseRunProgress } from "@/components/features/CaseRunProgress"
import { makeQueryClient } from "@/components/features/QueryProvider"

const replace = vi.hoisted(() => vi.fn())
const search = vi.hoisted(() => ({ value: "" }))
vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => new URLSearchParams(search.value),
}))

let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

beforeEach(() => {
  replace.mockReset()
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const sse = (events: [string, object][]) =>
  new Response(events.map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`).join(""), {
    headers: { "content-type": "text/event-stream" },
  })

function renderPage() {
  render(
    <QueryClientProvider client={makeQueryClient()}>
      <CaseRunProgress caseId="case_041" />
    </QueryClientProvider>
  )
}

describe("CaseRunProgress", () => {
  it("starts the run once when opened with ?start=1 and lists the steps", async () => {
    search.value = "start=1"
    fetchMock.mockImplementation(async (req) =>
      new URL(req.url).pathname.endsWith("/runs")
        ? sse([
            ["run_started", { case_id: "case_041", run_id: "r1", trace_url: null }],
            ["step_finished", { case_id: "case_041", node: "intake_documents" }],
            ["step_finished", { case_id: "case_041", node: "search_policy" }],
            ["awaiting_approval", { case_id: "case_041" }],
          ])
        : Response.json({})
    )
    renderPage()

    expect(await screen.findByText("Read documents")).toBeInTheDocument()
    expect(screen.getByText("Find policy clauses")).toBeInTheDocument()
    await waitFor(() => expect(replace).toHaveBeenCalledWith("/cases/case_041", { scroll: false }))
    const runCalls = fetchMock.mock.calls.filter(([r]) => r.url.endsWith("/runs"))
    expect(runCalls).toHaveLength(1)
  })

  it("does not start by itself without ?start=1, and offers a button", async () => {
    search.value = ""
    fetchMock.mockResolvedValue(sse([["finished", { case_id: "case_041" }]]))
    renderPage()
    expect(screen.getByText("Preparation has not started in this window.")).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()

    await userEvent.setup().click(screen.getByRole("button", { name: "Start preparation" }))
    expect(await screen.findByText("This case is finished.")).toBeInTheDocument()
  })

  it("explains a run already in progress", async () => {
    search.value = "start=1"
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "run_in_progress", message: "A run is in progress." } },
        { status: 409 }
      )
    )
    renderPage()
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "already being prepared in another window"
    )
  })
})
