import { QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { CaseRunProgress } from "@/components/features/CaseRunProgress"
import { makeQueryClient } from "@/components/features/QueryProvider"
import { seriousAxeViolations } from "@/lib/test/axe"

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

const runCalls = () => fetchMock.mock.calls.filter(([r]) => r.url.endsWith("/runs"))
const statusCalls = () => fetchMock.mock.calls.filter(([r]) => r.url.endsWith("/status")).length

function statusBody(run_status: string, status: string, current_step: string | null = null) {
  return { case_id: "case_041", status, run_status, current_step, steps: [] }
}

/** A CaseDetail with saved steps (times one per second apart from t0) and token use. */
function detailBody(steps: string[] = [], status = "running", tokensUsed = 0) {
  const t0 = Date.parse("2026-12-16T10:00:00Z")
  return {
    case_id: "case_041",
    status,
    as_of: "2026-12-01",
    updated_at: "2026-12-16T10:00:00Z",
    waiting_for_approval: status === "awaiting_approval",
    current_step: null,
    documents: [
      {
        id: 1,
        name: "a.pdf",
        original_name: "order.pdf",
        content_type: null,
        size: 1,
        is_scan: true,
      },
      {
        id: 2,
        name: "b.pdf",
        original_name: "note.pdf",
        content_type: null,
        size: 1,
        is_scan: false,
      },
    ],
    // Cumulative times: reading documents takes 6.1 s, every other step 1 s.
    steps: steps.map((step, i) => ({
      seq: i + 1,
      step,
      at: new Date(
        t0 +
          steps.slice(0, i + 1).reduce((ms, n) => ms + (n === "intake_documents" ? 6100 : 1000), 0)
      ).toISOString(),
    })),
    facts: steps.includes("intake_documents") ? [{}, {}, {}] : [],
    readiness: null,
    packet: null,
    approval: { decision: "pending" },
    reviewer_chat: [],
    guards: { max_tokens: 50000, tokens_used: tokensUsed },
    errors: [],
    packet_saved: false,
    run_id: "r0",
    trace_url: "https://smith.example/trace/r0",
  }
}

function renderPageWithContainer() {
  return render(
    <QueryClientProvider client={makeQueryClient()}>
      <CaseRunProgress caseId="case_041" />
    </QueryClientProvider>
  )
}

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
    // P-37: the page now reads GET /status first (reconnect); a case that never ran still
    // waits for the reviewer: no POST /runs until the button is pressed.
    fetchMock.mockImplementation(async (req) => {
      const path = new URL(req.url).pathname
      if (path.endsWith("/status")) return Response.json(statusBody("not_started", "new"))
      if (path.endsWith("/runs")) return sse([["finished", { case_id: "case_041" }]])
      return Response.json(detailBody())
    })
    renderPage()
    expect(await screen.findByText("Preparation has not started.")).toBeInTheDocument()
    expect(runCalls()).toHaveLength(0)

    await userEvent.setup().click(screen.getByRole("button", { name: "Start preparation" }))
    expect(await screen.findByText("This case is finished.")).toBeInTheDocument()
    expect(runCalls()).toHaveLength(1)
  })

  it("explains a run already in progress and follows it instead of failing", async () => {
    search.value = "start=1"
    fetchMock.mockImplementation(async (req) => {
      const path = new URL(req.url).pathname
      if (path.endsWith("/status")) return Response.json(statusBody("running", "running"))
      if (path.endsWith("/runs"))
        return Response.json(
          { error: { code: "run_in_progress", message: "A run is in progress." } },
          { status: 409 }
        )
      return Response.json(detailBody())
    })
    renderPage()
    // P-37: a 409 is no longer a dead end: the page follows the other request's run.
    expect(await screen.findByRole("status")).toHaveTextContent(
      "already being prepared in another window"
    )
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
    await waitFor(() => expect(statusCalls()).toBeGreaterThanOrEqual(2), { timeout: 4000 })
    expect(runCalls()).toHaveLength(1)
  })

  it("continues an interrupted run after a reload, from the saved steps", async () => {
    search.value = ""
    fetchMock.mockImplementation(async (req) => {
      const path = new URL(req.url).pathname
      if (path.endsWith("/status"))
        return Response.json(statusBody("running", "error", "search_policy"))
      if (path.endsWith("/runs"))
        return sse([
          ["run_started", { case_id: "case_041", run_id: "r1", trace_url: null }],
          ["step_finished", { case_id: "case_041", node: "search_policy" }],
        ])
      return Response.json(detailBody(["coordinator", "intake_documents", "coordinator"], "error"))
    })
    renderPage()

    expect(await screen.findByText(/Reconnected/)).toBeInTheDocument()
    await waitFor(() => expect(runCalls()).toHaveLength(1))
    expect(await screen.findByText("Read documents")).toBeInTheDocument()
    expect(
      screen.getByText("2 files, 3 facts found, 1 scanned document read by OCR")
    ).toBeInTheDocument()
    expect(screen.getByText("6.1 s")).toBeInTheDocument()
    expect(await screen.findByText("Find policy clauses")).toBeInTheDocument()
    // Continued once, never in a loop.
    await new Promise((r) => setTimeout(r, 50))
    expect(runCalls()).toHaveLength(1)
  })

  it("follows a run another request holds after a reload, without starting one", async () => {
    search.value = ""
    let atGate = false
    fetchMock.mockImplementation(async (req) => {
      const path = new URL(req.url).pathname
      if (path.endsWith("/status"))
        return Response.json(
          atGate
            ? statusBody("awaiting_approval", "awaiting_approval", "await_approval")
            : statusBody("running", "running", "assess_readiness")
        )
      if (path.endsWith("/runs")) return sse([])
      return Response.json(
        atGate
          ? detailBody(
              ["coordinator", "intake_documents", "coordinator", "search_policy"],
              "awaiting_approval",
              1912
            )
          : detailBody(["coordinator", "intake_documents"], "running", 800)
      )
    })
    renderPage()

    expect(await screen.findByText(/already being prepared in another window/)).toBeInTheDocument()
    expect(await screen.findByText("Tokens used: 800 / 50,000")).toBeInTheDocument()
    atGate = true
    expect(
      await screen.findByText(
        "The packet is ready for your review. Opening the review…",
        {},
        { timeout: 4000 }
      )
    ).toBeInTheDocument()
    expect(screen.getByText("Tokens used: 1,912 / 50,000")).toBeInTheDocument()
    expect(runCalls()).toHaveLength(0)
  })

  it("lists steps live with durations, the trace link and a spoken update", async () => {
    search.value = "start=1"
    fetchMock.mockImplementation(async (req) => {
      const path = new URL(req.url).pathname
      if (path.endsWith("/status")) return Response.json(statusBody("not_started", "new"))
      if (path.endsWith("/runs"))
        return sse([
          [
            "run_started",
            { case_id: "case_041", run_id: "r1", trace_url: "https://smith.example/r1" },
          ],
          ["step_finished", { case_id: "case_041", node: "coordinator" }],
          ["step_finished", { case_id: "case_041", node: "intake_documents" }],
        ])
      return Response.json(detailBody([], "new"))
    })
    const { container } = renderPageWithContainer()

    expect(await screen.findByText("Read documents")).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /View trace/ })).toHaveAttribute(
      "href",
      "https://smith.example/r1"
    )
    const live = container.querySelector('[aria-live="polite"]')
    await waitFor(() => expect(live).toHaveTextContent(/Read documents finished/))
    // The planned steps still to come are listed, not yet done.
    expect(screen.getByText("Draft cover letter")).toBeInTheDocument()
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
