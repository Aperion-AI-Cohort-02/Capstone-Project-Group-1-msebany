import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"

import { CriteriaChecklist, type CriterionResult } from "@/components/features/CriteriaChecklist"
import { STATUS_LOOK, type CriterionStatus } from "@/components/features/StatusChip"
import { seriousAxeViolations } from "@/lib/test/axe"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"

const CRITERIA = REVIEW_CASE.readiness!.criteria
const DOCS = REVIEW_CASE.documents
const STATUSES = Object.keys(STATUS_LOOK) as CriterionStatus[]

const row = (id: string) => {
  const el = document.querySelector(`[data-criterion="${id}"]`)
  if (!(el instanceof HTMLElement)) throw new Error(`no row ${id}`)
  return el
}

describe("CriteriaChecklist", () => {
  it.each(STATUSES)("shows %s as icon and text, not color alone", (status) => {
    const one: CriterionResult = { criterion: "C6", status, rationale: "Because." }
    render(<CriteriaChecklist criteria={[one]} />)
    const chip = within(row("C6")).getByText(STATUS_LOOK[status].label)
    expect(chip).toBeInTheDocument()
    expect(chip.querySelector("svg")).not.toBeNull()
  })

  it("renders every status together, C1 to C7 in order", () => {
    const mixed: CriterionResult[] = STATUSES.map((status, i) => ({
      criterion: `C${5 - i}` as CriterionResult["criterion"],
      status,
      rationale: `Rationale ${status}`,
    }))
    render(<CriteriaChecklist criteria={mixed} />)
    const ids = [...document.querySelectorAll("[data-criterion]")].map((el) =>
      el.getAttribute("data-criterion")
    )
    expect(ids).toEqual(["C1", "C2", "C3", "C4", "C5"])
    for (const status of STATUSES) {
      expect(screen.getByText(STATUS_LOOK[status].label)).toBeInTheDocument()
      expect(screen.getByText(`Rationale ${status}`)).toBeInTheDocument()
    }
  })

  it("shows titles, rationale, conflicts and policy clauses", () => {
    render(<CriteriaChecklist criteria={CRITERIA} documents={DOCS} />)
    expect(screen.getAllByRole("heading", { level: 3 })).toHaveLength(7)
    const c4 = row("C4")
    expect(within(c4).getByText("Six weeks of conservative care")).toBeInTheDocument()
    expect(within(c4).getByText(/red-flag exception applies/)).toBeInTheDocument()
    expect(within(c4).getByText("Conflict:")).toBeInTheDocument()
    expect(within(c4).getByText(/Therapy start date differs/)).toBeInTheDocument()
    expect(within(c4).getByText("C4.1, C4.4")).toBeInTheDocument()
  })

  it("shows citations as buttons with the uploaded file name", async () => {
    const onCite = vi.fn()
    render(<CriteriaChecklist criteria={CRITERIA} documents={DOCS} onCite={onCite} />)
    const button = screen.getByRole("button", { name: "Show source card.jpg p1 L4" })
    expect(button).toHaveTextContent("card.jpg p1 L4")
    await userEvent.click(button)
    expect(onCite).toHaveBeenCalledWith(CRITERIA[0]!.evidence![0])
  })

  it("opens a citation with the keyboard", async () => {
    const onCite = vi.fn()
    render(<CriteriaChecklist criteria={CRITERIA} documents={DOCS} onCite={onCite} />)
    await userEvent.tab()
    expect(screen.getByRole("button", { name: "Show source card.jpg p1 L4" })).toHaveFocus()
    await userEvent.tab()
    await userEvent.keyboard("{Enter}")
    expect(onCite).toHaveBeenCalledWith(CRITERIA[1]!.evidence![0])
  })

  it("marks the open citation as pressed", () => {
    const active = CRITERIA[2]!.evidence![0]
    render(<CriteriaChecklist criteria={CRITERIA} documents={DOCS} activeCite={active} />)
    const pressed = screen.getAllByRole("button", { pressed: true })
    expect(pressed).toHaveLength(1)
    expect(pressed[0]).toHaveTextContent("order.pdf p1 L7")
  })

  it("explains an empty list", () => {
    render(<CriteriaChecklist criteria={[]} />)
    expect(screen.getByText(/No criteria were assessed/)).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<CriteriaChecklist criteria={CRITERIA} documents={DOCS} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
