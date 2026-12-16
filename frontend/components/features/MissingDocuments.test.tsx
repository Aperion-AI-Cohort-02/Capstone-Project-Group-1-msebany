import { render, screen, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { MissingDocuments, type MissingDocument } from "@/components/features/MissingDocuments"
import { seriousAxeViolations } from "@/lib/test/axe"

const MISSING: MissingDocument[] = [
  {
    doc_type: "therapy_record",
    policy_clause: "C7.2",
    reason: "Physical therapy notes are needed to show six weeks of care.",
  },
  { doc_type: "insurance_card", policy_clause: "C7.1", reason: "No copy of the member card." },
]

describe("MissingDocuments", () => {
  it("says none for both when nothing is missing", () => {
    render(<MissingDocuments missing={[]} conflictCount={0} />)
    expect(screen.getByText("Missing documents:").parentElement).toHaveTextContent(
      "Missing documents:none"
    )
    expect(screen.getByText("Conflicts:").parentElement).toHaveTextContent("Conflicts:none")
    expect(screen.queryByRole("list")).toBeNull()
  })

  it("lists each missing document with its type, reason and clause", () => {
    render(<MissingDocuments missing={MISSING} conflictCount={2} />)
    const items = within(screen.getByRole("list", { name: "Missing documents" })).getAllByRole(
      "listitem"
    )
    expect(items).toHaveLength(2)
    expect(items[0]).toHaveTextContent("Therapy record")
    expect(items[0]).toHaveTextContent("Policy clause C7.2")
    expect(items[0]).toHaveTextContent(/six weeks of care/)
    expect(items[1]).toHaveTextContent("Insurance card")
    expect(screen.getByText(/2, shown with their criteria/)).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<MissingDocuments missing={MISSING} conflictCount={1} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
