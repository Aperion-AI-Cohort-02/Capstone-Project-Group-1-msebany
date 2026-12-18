import { QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { ApprovalActions } from "@/components/features/ApprovalActions"
import { DISCLAIMER } from "@/components/features/CaseReview"
import { makeQueryClient } from "@/components/features/QueryProvider"
import { caseKeys, useCase } from "@/hooks/use-cases"
import type { CaseDetail } from "@/lib/api/client"
import { seriousAxeViolations } from "@/lib/test/axe"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"
import { asRole } from "@/lib/test/session"
import type { Role } from "@/lib/auth/roles"

const push = vi.fn()
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }))
const toastError = vi.fn()
vi.mock("sonner", () => ({ toast: { error: (...a: unknown[]) => toastError(...a) } }))

type FetchMock = ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>
let fetchMock: FetchMock

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
  push.mockReset()
  toastError.mockReset()
})
afterEach(() => vi.unstubAllGlobals())

/** The actions over the cached case, as CaseReview renders them (cache never refetched). */
function Harness() {
  const { data } = useCase("case_026")
  return data ? <ApprovalActions detail={data} disclaimer={DISCLAIMER} /> : null
}

function setup(detail: CaseDetail = REVIEW_CASE, role: Role = "reviewer") {
  const client = makeQueryClient()
  client.setDefaultOptions({ queries: { retry: false, staleTime: Infinity } })
  client.setQueryData(caseKeys.detail("case_026"), detail)
  const view = render(
    <QueryClientProvider client={client}>
      <Harness />
    </QueryClientProvider>,
    { wrapper: asRole(role) }
  )
  return { client, ...view }
}

const decided = (decision: CaseDetail["approval"]["decision"], note: string | null = null) => ({
  ...REVIEW_CASE,
  status: decision === "approved" ? "saved" : decision,
  waiting_for_approval: false,
  packet_saved: decision === "approved",
  approval: { decision, reviewer: "rev", decided_at: "2026-12-15T14:02:00", note },
})

const posted = async () => {
  const request = fetchMock.mock.calls.at(-1)![0]
  expect(new URL(request.url).pathname).toBe("/api/cases/case_026/approval")
  return request.json()
}

describe("ApprovalActions", () => {
  it("offers the three decisions while the case waits for one", () => {
    setup()
    for (const name of ["Approve packet", "Request changes", "Reject"]) {
      expect(screen.getByRole("button", { name })).toBeEnabled()
    }
  })

  it("repeats route, QA result and disclaimer before approving, then opens the packet", async () => {
    let answer!: (r: Response) => void
    fetchMock.mockReturnValue(new Promise<Response>((resolve) => (answer = resolve)))
    setup()
    await userEvent.click(screen.getByRole("button", { name: "Approve packet" }))

    const dialog = screen.getByRole("dialog", { name: "Approve the packet for case_026?" })
    expect(within(dialog).getByText("Route")).toBeInTheDocument()
    expect(within(dialog).getByText("Expedited")).toBeInTheDocument()
    expect(within(dialog).getByText("QA passed")).toBeInTheDocument()
    expect(within(dialog).getByText(DISCLAIMER)).toBeInTheDocument()
    expect(await seriousAxeViolations(dialog)).toEqual([])

    await userEvent.click(within(dialog).getByRole("button", { name: "Approve packet" }))
    expect(await posted()).toEqual({ decision: "approved", note: null })

    // Optimistic: shown as approved before the server answers.
    expect(await screen.findByText("Approved")).toBeInTheDocument()
    expect(screen.getByText("Saving the decision…")).toBeInTheDocument()
    expect(screen.queryByRole("button", { name: "Reject" })).not.toBeInTheDocument()
    expect(push).not.toHaveBeenCalled()

    answer(Response.json(decided("approved")))
    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_026/packet"))
    expect(screen.getByText(/by rev/)).toBeInTheDocument()
  })

  it("cancelling the approval sends nothing", async () => {
    setup()
    await userEvent.click(screen.getByRole("button", { name: "Approve packet" }))
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }))
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ["Reject", "Reject this case?", "Reject case", "rejected"],
    ["Request changes", "Request changes?", "Request changes", "changes_requested"],
  ] as const)("%s needs a note", async (open, title, confirm, decision) => {
    fetchMock.mockResolvedValue(Response.json(decided(decision, "Wrong DOB on the order")))
    setup()
    await userEvent.click(screen.getByRole("button", { name: open }))
    const dialog = screen.getByRole("dialog", { name: title })

    await userEvent.click(within(dialog).getByRole("button", { name: confirm }))
    expect(within(dialog).getByRole("alert")).toHaveTextContent("Write a short note")
    const note = within(dialog).getByLabelText("Note (required)")
    expect(note).toHaveAttribute("aria-invalid", "true")
    expect(fetchMock).not.toHaveBeenCalled()

    await userEvent.type(note, "   ") // spaces only are not a note
    await userEvent.click(within(dialog).getByRole("button", { name: confirm }))
    expect(fetchMock).not.toHaveBeenCalled()
    expect(await seriousAxeViolations(dialog)).toEqual([])

    await userEvent.clear(note)
    await userEvent.type(note, "  Wrong DOB on the order ")
    await userEvent.click(within(dialog).getByRole("button", { name: confirm }))
    expect(await posted()).toEqual({ decision, note: "Wrong DOB on the order" })
    expect(await screen.findByText("Note:")).toBeInTheDocument()
    expect(screen.getByText("Wrong DOB on the order")).toBeInTheDocument()
    expect(push).not.toHaveBeenCalled()
  })

  it("rolls back and explains when the decision fails, and Retry sends it again", async () => {
    fetchMock.mockResolvedValueOnce(
      Response.json(
        { error: { code: "run_in_progress", message: "A run for this case is in progress." } },
        { status: 409 }
      )
    )
    const { client } = setup()
    await userEvent.click(screen.getByRole("button", { name: "Reject" }))
    await userEvent.type(screen.getByLabelText("Note (required)"), "Duplicate request")
    await userEvent.click(screen.getByRole("button", { name: "Reject case" }))

    const alert = await screen.findByRole("alert")
    expect(alert).toHaveTextContent("The decision was not saved.")
    expect(alert).toHaveTextContent("A run for this case is in progress.")
    expect(client.getQueryData(caseKeys.detail("case_026"))).toEqual(REVIEW_CASE)
    expect(screen.getByRole("button", { name: "Approve packet" })).toBeEnabled()
    expect(toastError).toHaveBeenCalledWith("The decision was not saved", {
      description: "A run for this case is in progress.",
    })

    fetchMock.mockResolvedValueOnce(Response.json(decided("rejected", "Duplicate request")))
    await userEvent.click(within(alert).getByRole("button", { name: "Retry" }))
    expect(await posted()).toEqual({ decision: "rejected", note: "Duplicate request" })
    expect(await screen.findByText("Rejected")).toBeInTheDocument()
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  })

  it("shows the saved decision instead of the buttons on a decided case", async () => {
    const { container } = setup(decided("changes_requested", "Add the therapy record"))
    expect(screen.queryByRole("button", { name: "Approve packet" })).not.toBeInTheDocument()
    expect(screen.getByText("Changes requested")).toBeInTheDocument()
    expect(screen.getByText(/by rev/)).toBeInTheDocument()
    expect(screen.getByText("Add the therapy record")).toBeInTheDocument()
    expect(await seriousAxeViolations(container)).toEqual([])
  })

  it("gives a viewer no decision controls, with a short reason", () => {
    setup(REVIEW_CASE, "viewer")
    for (const name of ["Approve packet", "Request changes", "Reject"]) {
      expect(screen.queryByRole("button", { name })).not.toBeInTheDocument()
    }
    expect(screen.getByText(/cannot approve, reject or request changes/)).toBeInTheDocument()
  })

  it("offers the decisions to an admin", () => {
    setup(REVIEW_CASE, "admin")
    expect(screen.getByRole("button", { name: "Approve packet" })).toBeEnabled()
  })

  it("marks a deleted approver (account closed)", () => {
    setup({ ...decided("approved"), reviewer_account_closed: true })
    expect(screen.getByText(/by rev \(account closed\)/)).toBeInTheDocument()
  })
})
