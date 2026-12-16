import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { EvidenceViewer } from "@/components/features/EvidenceViewer"
import { ApiError } from "@/lib/api/client"
import { seriousAxeViolations } from "@/lib/test/axe"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"
import type { SourceRef } from "@/lib/review-labels"

type Line = { number: number; text: string; ocr: boolean }
type PageQuery = {
  isPending: boolean
  isError: boolean
  data?: {
    document_id: number
    name: string
    page: number | null
    page_count: number
    lines: Line[]
  }
  error?: ApiError
  refetch: () => Promise<unknown>
}

let pageQuery: PageQuery
const useDocumentPage = vi.fn<(...args: unknown[]) => PageQuery>(() => pageQuery)
vi.mock("@/hooks/use-cases", () => ({
  useDocumentPage: (...args: unknown[]) => useDocumentPage(...args),
}))

const DOCS = REVIEW_CASE.documents
const ORDER_L7: SourceRef = { file: "d1.pdf", page: 1, line: 7, quote: "Dx: M51.16" }

const lines = (n: number, ocr = false): Line[] =>
  Array.from({ length: n }, (_, i) => ({ number: i + 1, text: `Line text ${i + 1}`, ocr }))

const loaded = (ls: Line[], page: number | null = 1): PageQuery => ({
  isPending: false,
  isError: false,
  data: { document_id: 1, name: "d1.pdf", page, page_count: 1, lines: ls },
  refetch: vi.fn(),
})

const scrollIntoView = vi.fn()

beforeEach(() => {
  pageQuery = loaded(lines(12))
  useDocumentPage.mockClear()
  scrollIntoView.mockClear()
  Element.prototype.scrollIntoView = scrollIntoView
})
afterEach(() => {
  // jsdom has no scrollIntoView of its own.
  delete (Element.prototype as Partial<Element>).scrollIntoView
})

const view = (cite: SourceRef | null) =>
  render(<EvidenceViewer caseId="case_026" cite={cite} documents={DOCS} />)

describe("EvidenceViewer", () => {
  it("asks for a citation before one is chosen and fetches nothing", () => {
    view(null)
    expect(screen.getByText(/Choose a citation/)).toBeInTheDocument()
    expect(useDocumentPage).not.toHaveBeenCalled()
    expect(screen.queryByRole("link", { name: /Open original/ })).not.toBeInTheDocument()
  })

  it("shows the page's numbered lines with the cited one highlighted and scrolled to", () => {
    view(ORDER_L7)
    expect(useDocumentPage).toHaveBeenCalledWith("case_026", 1, 1)
    expect(screen.getByText("order.pdf, page 1, line 7")).toBeInTheDocument()
    const region = screen.getByRole("region", { name: "Text of order.pdf, page 1" })
    expect(within(region).getAllByRole("listitem")).toHaveLength(12)
    const current = region.querySelectorAll('[aria-current="true"]')
    expect(current).toHaveLength(1)
    expect(current[0]).toHaveAttribute("data-line", "7")
    expect(current[0]).toHaveTextContent("Cited line 7Line text 7Cited")
    expect(scrollIntoView).toHaveBeenCalledTimes(1)
    expect(scrollIntoView.mock.contexts[0]).toBe(current[0])
  })

  it("moves the highlight and scrolls again when another line is cited", () => {
    const { rerender } = view(ORDER_L7)
    rerender(<EvidenceViewer caseId="case_026" cite={{ ...ORDER_L7, line: 2 }} documents={DOCS} />)
    const current = document.querySelectorAll('[aria-current="true"]')
    expect(current).toHaveLength(1)
    expect(current[0]).toHaveAttribute("data-line", "2")
    expect(scrollIntoView).toHaveBeenCalledTimes(2)
  })

  it("scrolls again when the same line is cited again", () => {
    const { rerender } = view(ORDER_L7)
    rerender(<EvidenceViewer caseId="case_026" cite={{ ...ORDER_L7 }} documents={DOCS} />)
    expect(scrollIntoView).toHaveBeenCalledTimes(2)
  })

  it("renders document text as plain text, never as HTML", () => {
    pageQuery = loaded([{ number: 7, text: "<img src=x onerror=alert(1)>", ocr: false }])
    const { container } = view(ORDER_L7)
    expect(container.querySelector("img")).toBeNull()
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument()
  })

  it("links PDFs to the original file only", () => {
    const { rerender } = view(ORDER_L7)
    const link = screen.getByRole("link", { name: /Open original order\.pdf/ })
    expect(link).toHaveAttribute("href", "/api/cases/case_026/documents/1")
    expect(link).toHaveAttribute("target", "_blank")
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"))

    rerender(
      <EvidenceViewer
        caseId="case_026"
        cite={{ file: "d2.jpg", page: 1, line: 4 }}
        documents={DOCS}
      />
    )
    expect(screen.queryByRole("link", { name: /Open original/ })).not.toBeInTheDocument()
  })

  it("asks for a DOCX without a page and says when lines come from OCR", () => {
    pageQuery = loaded(lines(5, true), null)
    view({ file: "d3.pdf", line: 3 })
    expect(useDocumentPage).toHaveBeenCalledWith("case_026", 3, null)
    expect(screen.getByText(/Read by OCR/)).toBeInTheDocument()
  })

  it("shows skeletons while the text loads", () => {
    pageQuery = { isPending: true, isError: false, refetch: vi.fn() }
    view(ORDER_L7)
    expect(screen.getByLabelText("Loading document text")).toHaveAttribute("aria-busy", "true")
  })

  it("explains an error, keeps the stored quote and retries", async () => {
    const refetch = vi.fn()
    pageQuery = {
      isPending: false,
      isError: true,
      error: new ApiError(502, "backend_unavailable", "The server did not answer."),
      refetch,
    }
    view(ORDER_L7)
    const alert = screen.getByRole("alert")
    expect(alert).toHaveTextContent("Could not load the document text.")
    expect(alert).toHaveTextContent("The server did not answer.")
    expect(alert).toHaveTextContent("Dx: M51.16")
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }))
    expect(refetch).toHaveBeenCalled()
  })

  it("says when the cited line or document is not there, and when a page is empty", () => {
    const { rerender } = view({ ...ORDER_L7, line: 40 })
    expect(screen.getByText("Line 40 is not on this page.")).toBeInTheDocument()
    expect(document.querySelector('[aria-current="true"]')).toBeNull()

    rerender(
      <EvidenceViewer caseId="case_026" cite={{ file: "gone.pdf", line: 1 }} documents={DOCS} />
    )
    expect(screen.getByText(/not in the case's file list/)).toBeInTheDocument()

    pageQuery = loaded([])
    rerender(<EvidenceViewer caseId="case_026" cite={ORDER_L7} documents={DOCS} />)
    expect(screen.getByText("No text was found on this page.")).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = view(ORDER_L7)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
