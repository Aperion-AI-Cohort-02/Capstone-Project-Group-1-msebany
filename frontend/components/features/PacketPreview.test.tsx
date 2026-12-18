import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { footnoteText, PACKET_DISCLAIMER, PacketPreview } from "@/components/features/PacketPreview"
import { ApiError, type CaseDetail, type Schemas } from "@/lib/api/client"
import { seriousAxeViolations } from "@/lib/test/axe"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"

type Query<T> = {
  isPending: boolean
  isError: boolean
  data?: T
  error?: ApiError
  refetch: () => Promise<unknown>
}

// Synthetic: a short letter whose two claims appear in the text, and one that does not.
const PACKET: Schemas["PacketResponse"] = {
  case_id: "case_001",
  route: "standard",
  saved_at: "2026-12-15T14:02:00",
  readiness: REVIEW_CASE.readiness!,
  packet: {
    route: "standard",
    letter_text:
      "To: Utilization Management\n\nCoverage: coverage is active.\n\nOrder: the order is signed.\n",
    claims: [
      {
        text: "coverage is active.",
        fact_sources: [{ file: "d1.pdf", page: 1, line: 7 }],
        policy_clauses: ["C1.1"],
      },
      {
        text: "the order is signed.",
        fact_sources: [
          { file: "d1.pdf", page: 1, line: 9 },
          { file: "d1.pdf", page: 1, line: 9 },
        ],
        policy_clauses: [],
      },
      { text: "Not in the letter.", fact_sources: [], policy_clauses: ["C7.2"] },
    ],
    attachments: [],
  },
}
const DETAIL: CaseDetail = {
  ...REVIEW_CASE,
  case_id: "case_001",
  packet_saved: true,
  approval: { decision: "approved", reviewer: "Dana Reviewer", decided_at: "2026-12-15T14:02:00" },
}

let packet: Query<Schemas["PacketResponse"]>
let detail: Query<CaseDetail>

vi.mock("@/hooks/use-cases", () => ({
  usePacket: () => packet,
  useCase: () => detail,
  packetPdfUrl: (id: string) => `/api/cases/${id}/packet.pdf`,
}))

const ok = <T,>(data: T): Query<T> => ({ isPending: false, isError: false, data, refetch: vi.fn() })
const failed = <T,>(error: ApiError): Query<T> => ({
  isPending: false,
  isError: true,
  error,
  refetch: vi.fn(),
})

beforeEach(() => {
  packet = ok(PACKET)
  detail = ok(DETAIL)
})

describe("PacketPreview", () => {
  it("shows the approval, disclaimer and a Download PDF link", () => {
    render(<PacketPreview caseId="case_001" />)
    expect(screen.getByRole("heading", { name: "Packet for case_001" })).toBeInTheDocument()
    expect(screen.getByText(/Approved by Dana Reviewer on 15 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByText(PACKET_DISCLAIMER)).toBeInTheDocument()
    const download = screen.getByRole("link", { name: "Download PDF" })
    expect(download).toHaveAttribute("href", "/api/cases/case_001/packet.pdf")
    expect(download).toHaveAttribute("download", "packet-case_001.pdf")
    expect(screen.getByRole("link", { name: "Case review" })).toHaveAttribute(
      "href",
      "/cases/case_001"
    )
  })

  it("puts footnote markers after the cited claims, linked to their citations", () => {
    render(<PacketPreview caseId="case_001" />)
    const letter = screen.getByRole("article", { name: "Letter preview" })
    const markers = within(letter).getAllByRole("link", { name: /^Citation/ })
    expect(markers.map((m) => m.textContent)).toEqual(["1", "2"])
    expect(markers[0]).toHaveAttribute("href", "#fn-1")
    const notes = within(screen.getByRole("region", { name: "Citations" })).getAllByRole("listitem")
    expect(notes).toHaveLength(3)
    expect(notes[0]).toHaveTextContent("order.pdf, page 1, line 7; CRHP-RAD-014 §C1.1")
    expect(notes[1]).toHaveTextContent(/^2order\.pdf, page 1, line 9$/) // repeated source once
    expect(notes[2]).toHaveTextContent("CRHP-RAD-014 §C7.2 (not quoted in the letter text)")
    expect(notes[0]).toHaveAttribute("id", "fn-1")
  })

  it("marks a deleted approver (account closed)", () => {
    detail = ok({ ...DETAIL, reviewer_account_closed: true })
    render(<PacketPreview caseId="case_001" />)
    expect(
      screen.getByText(/Approved by Dana Reviewer \(account closed\) on 15 Dec 2026/)
    ).toBeInTheDocument()
  })

  it("falls back to the save time while the case is loading", () => {
    detail = { isPending: true, isError: false, refetch: vi.fn() }
    render(<PacketPreview caseId="case_001" />)
    expect(screen.getByText(/^Approved on 15 Dec 2026/)).toBeInTheDocument()
  })

  it("shows a skeleton while loading", () => {
    packet = { isPending: true, isError: false, refetch: vi.fn() }
    render(<PacketPreview caseId="case_001" />)
    expect(screen.getByLabelText("Loading packet")).toHaveAttribute("aria-busy", "true")
  })

  it("explains a case that is not approved yet", () => {
    packet = failed(new ApiError(404, "packet_not_found", "This case has no approved packet."))
    render(<PacketPreview caseId="case_001" />)
    expect(screen.getByRole("heading", { name: "No approved packet yet" })).toBeInTheDocument()
    expect(screen.getByRole("link", { name: "Open the case review" })).toHaveAttribute(
      "href",
      "/cases/case_001"
    )
    expect(screen.queryByRole("link", { name: "Download PDF" })).toBeNull()
  })

  it("shows other errors with a Retry", async () => {
    const error = failed<Schemas["PacketResponse"]>(
      new ApiError(502, "backend_unreachable", "The backend could not be reached.")
    )
    packet = error
    render(<PacketPreview caseId="case_001" />)
    const alert = screen.getByRole("alert")
    expect(alert).toHaveTextContent("The backend could not be reached.")
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }))
    expect(error.refetch).toHaveBeenCalled()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<PacketPreview caseId="case_001" />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})

describe("footnoteText", () => {
  it("says when a claim cites nothing", () => {
    expect(footnoteText({ text: "x", fact_sources: [], policy_clauses: [] })).toBe(
      "No source cited"
    )
  })
})
