import { fireEvent, render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { CasesDashboard } from "@/components/features/CasesDashboard"
import { ApiError, type CaseKpis, type CaseList, type CaseSummary } from "@/lib/api/client"
import { seriousAxeViolations } from "@/lib/test/axe"
import { AsReviewer, asRole } from "@/lib/test/session"

type Query<T> = {
  isPending: boolean
  isError: boolean
  data?: T
  error?: ApiError
  refetch: () => Promise<unknown>
}

const replace = vi.hoisted(() => vi.fn())
let search = new URLSearchParams()
let list: Query<CaseList>
let kpis: Query<CaseKpis>
const listParams = vi.hoisted(() => ({ last: undefined as unknown }))

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace }),
  useSearchParams: () => search,
}))
vi.mock("@/hooks/use-cases", () => ({
  useCases: (params: unknown) => {
    listParams.last = params
    return list
  },
  useCaseKpis: () => kpis,
}))

const item = (over: Partial<CaseSummary> = {}): CaseSummary => ({
  case_id: "case_026",
  status: "awaiting_approval",
  as_of: "2026-12-01",
  route: "expedited",
  risk: "high",
  risk_score: 0.81,
  member: "J. D•••",
  updated_at: new Date(Date.now() - 2 * 60_000).toISOString(),
  ...over,
})

const ok = <T,>(data: T): Query<T> => ({
  isPending: false,
  isError: false,
  data,
  refetch: vi.fn(),
})
const page = (items: CaseSummary[], total = items.length): CaseList => ({
  items,
  total,
  page: 1,
  page_size: 20,
})

beforeEach(() => {
  replace.mockReset()
  search = new URLSearchParams()
  list = ok(
    page([
      item(),
      item({
        case_id: "case_001",
        status: "saved",
        route: "standard",
        risk: "low",
        risk_score: 0.12,
        member: "A. M•••",
      }),
      item({ case_id: "case_041", status: "new", route: null, risk: null, member: null }),
    ])
  )
  kpis = ok({ awaiting_review: 12, missing_documents: 3, high_risk: 2, approved: 27, total: 44 })
})

describe("CasesDashboard", () => {
  it("shows the queue counts and the cases with masked members, status words and risk", () => {
    render(<CasesDashboard />, { wrapper: AsReviewer })
    const summary = screen.getByRole("region", { name: "Queue summary" })
    expect(
      within(summary).getByRole("button", { name: /Awaiting review\s*12/ })
    ).toBeInTheDocument()
    expect(within(summary).getByRole("button", { name: /Approved\s*27/ })).toBeInTheDocument()

    const rows = screen.getAllByRole("row").slice(1)
    expect(rows).toHaveLength(3)
    const first = within(rows[0]!)
    expect(first.getByRole("link", { name: "case_026" })).toHaveAttribute("href", "/cases/case_026")
    expect(first.getByText("J. D•••")).toBeInTheDocument()
    expect(first.getByText("Awaiting review")).toBeInTheDocument()
    expect(first.getByText("Expedited")).toBeInTheDocument()
    expect(first.getByText("0.81")).toBeInTheDocument()
    expect(first.getByText("2 minutes ago")).toBeInTheDocument()
    expect(within(rows[2]!).getByText("Not read yet")).toBeInTheDocument()
    expect(within(rows[2]!).getByText("Not started")).toBeInTheDocument()
    expect(screen.getByText("3 cases")).toBeInTheDocument()
  })

  it("never shows more than the masked name", () => {
    const { container } = render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(container.textContent).not.toMatch(/Doe|Jane/)
  })

  it("shows skeleton rows while loading", () => {
    list = { isPending: true, isError: false, refetch: vi.fn() }
    kpis = { isPending: true, isError: false, refetch: vi.fn() }
    render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(screen.getByRole("table", { name: "Cases" })).toHaveAttribute("aria-busy", "true")
    expect(screen.getAllByRole("row")).toHaveLength(6)
  })

  it("invites the first upload when there are no cases", () => {
    list = ok(page([]))
    render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(screen.getByRole("heading", { name: "No cases yet" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "New case" })).toHaveAttribute("href", "/cases/new")
    expect(screen.queryByRole("region", { name: "Queue summary" })).not.toBeInTheDocument()
  })

  it("offers a viewer no New case link", () => {
    list = ok(page([]))
    render(<CasesDashboard />, { wrapper: asRole("viewer") })
    expect(screen.getByRole("heading", { name: "No cases yet" })).toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "New case" })).not.toBeInTheDocument()
  })

  it("says when filters match nothing, and clears them", async () => {
    search = new URLSearchParams("risk=high&sort=risk")
    list = ok(page([]))
    render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(
      screen.getByRole("heading", { name: "No cases match these filters" })
    ).toBeInTheDocument()
    await userEvent.setup().click(screen.getByRole("button", { name: "Clear filters" }))
    expect(replace).toHaveBeenCalledWith("/?sort=risk", { scroll: false })
  })

  it("explains a load error and retries", async () => {
    const refetch = vi.fn()
    list = {
      isPending: false,
      isError: true,
      error: new ApiError(503, "unavailable", "Service unavailable."),
      refetch,
    }
    render(<CasesDashboard />, { wrapper: AsReviewer })
    const alert = screen.getByRole("alert")
    expect(alert).toHaveTextContent("Could not load the cases.")
    expect(alert).toHaveTextContent("Service unavailable.")
    await userEvent.setup().click(within(alert).getByRole("button", { name: "Retry" }))
    expect(refetch).toHaveBeenCalled()
  })

  it("sorts from the column headers and reports the order", async () => {
    render(<CasesDashboard />, { wrapper: AsReviewer })
    const updated = screen.getByRole("columnheader", { name: /Updated/ })
    expect(updated).toHaveAttribute("aria-sort", "descending")
    expect(screen.getByRole("columnheader", { name: /Risk/ })).toHaveAttribute("aria-sort", "none")
    await userEvent.setup().click(screen.getByRole("button", { name: /^Case/ }))
    expect(replace).toHaveBeenCalledWith("/?sort=case&order=asc", { scroll: false })
  })

  it("reads sort and filters from the URL into the API query", () => {
    search = new URLSearchParams("sort=risk&order=asc&route=expedited&page=2")
    render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(listParams.last).toEqual({ sort: "risk", order: "asc", route: "expedited", page: 2 })
    expect(screen.getByRole("columnheader", { name: /Risk/ })).toHaveAttribute(
      "aria-sort",
      "ascending"
    )
  })

  it("filters from the selects and from a queue count, which toggles", async () => {
    render(<CasesDashboard />, { wrapper: AsReviewer })
    fireEvent.change(screen.getByLabelText("Risk"), { target: { value: "high" } })
    expect(replace).toHaveBeenLastCalledWith("/?risk=high", { scroll: false })

    await userEvent.setup().click(screen.getByRole("button", { name: /Awaiting review/ }))
    expect(replace).toHaveBeenLastCalledWith("/?status=awaiting_approval", { scroll: false })
  })

  it("shows an active queue count as pressed and clears it on a second click", async () => {
    search = new URLSearchParams("status=awaiting_approval")
    render(<CasesDashboard />, { wrapper: AsReviewer })
    const card = screen.getByRole("button", { name: /Awaiting review/ })
    expect(card).toHaveAttribute("aria-pressed", "true")
    await userEvent.setup().click(card)
    expect(replace).toHaveBeenLastCalledWith("/", { scroll: false })
  })

  it("pages through long lists", async () => {
    list = ok({ ...page([item()], 45), page: 1 })
    render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(screen.getByText("Page 1 of 3")).toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled()
    await userEvent.setup().click(screen.getByRole("button", { name: "Next" }))
    expect(replace).toHaveBeenLastCalledWith("/?page=2", { scroll: false })
  })

  it("has no serious accessibility problems", async () => {
    const { container } = render(<CasesDashboard />, { wrapper: AsReviewer })
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
