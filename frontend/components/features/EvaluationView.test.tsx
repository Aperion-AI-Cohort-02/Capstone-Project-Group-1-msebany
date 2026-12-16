import { QueryClientProvider } from "@tanstack/react-query"
import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { makeQueryClient } from "@/components/features/QueryProvider"
import { seriousAxeViolations } from "@/lib/test/axe"
import { EVALUATION_FIXTURE } from "@/lib/test/evaluation-fixture"

import { EvaluationView } from "./EvaluationView"

let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

function renderView() {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false } })
  return render(
    <QueryClientProvider client={client}>
      <EvaluationView />
    </QueryClientProvider>
  )
}

describe("EvaluationView", () => {
  it("shows the cards, the chart table, the misses and the LangSmith fallback", async () => {
    fetchMock.mockResolvedValue(Response.json(EVALUATION_FIXTURE))
    renderView()
    expect(await screen.findByText("1 of 4 targets met")).toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Key-field extraction" })).toBeInTheDocument()
    expect(screen.getByRole("table", { name: /rules only vs rules \+ Gemini/ })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: /Open case_036 in New case/ })).toBeInTheDocument()
    expect(screen.getByText(/Comparison link not configured/)).toBeInTheDocument()
  })

  it("links to the configured comparison in a new tab", async () => {
    const url = "https://smith.langchain.com/o/x/datasets/y/compare?selectedSessions=a,b"
    fetchMock.mockResolvedValue(
      Response.json({ ...EVALUATION_FIXTURE, langsmith_compare_url: url })
    )
    renderView()
    const link = await screen.findByRole("link", { name: /LangSmith experiment comparison/ })
    expect(link).toHaveAttribute("href", url)
    expect(link).toHaveAttribute("rel", "noopener noreferrer")
  })

  it("explains an empty reports folder", async () => {
    const empty = EVALUATION_FIXTURE.metrics.map((m) => ({
      ...m,
      value: null,
      display: "—",
      status: "not_measured" as const,
    }))
    fetchMock.mockResolvedValue(
      Response.json({ ...EVALUATION_FIXTURE, metrics: empty, comparison: [], route_misses: [] })
    )
    renderView()
    expect(await screen.findByText("No evaluation results to show")).toBeInTheDocument()
  })

  it("offers a retry when the API fails", async () => {
    fetchMock.mockResolvedValueOnce(
      Response.json({ error: { code: "unavailable", message: "Down" } }, { status: 503 })
    )
    renderView()
    expect(await screen.findByText("Evaluation results could not be loaded")).toBeInTheDocument()
    fetchMock.mockResolvedValue(Response.json(EVALUATION_FIXTURE))
    await userEvent.setup().click(screen.getByRole("button", { name: "Try again" }))
    expect(await screen.findByText("1 of 4 targets met")).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    fetchMock.mockResolvedValue(Response.json(EVALUATION_FIXTURE))
    const { container } = renderView()
    await screen.findByText("1 of 4 targets met")
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
