import { QueryClientProvider } from "@tanstack/react-query"
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { NewCaseForm } from "@/components/features/NewCaseForm"
import { makeQueryClient } from "@/components/features/QueryProvider"
import { ApiError } from "@/lib/api/client"

const push = vi.hoisted(() => vi.fn())
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }))

const toastSuccess = vi.hoisted(() => vi.fn())
vi.mock("sonner", () => ({ toast: { success: toastSuccess } }))

const uploadMock = vi.hoisted(() => vi.fn())
vi.mock("@/lib/blob-upload", () => ({ uploadToBlob: uploadMock }))

let fetchMock: ReturnType<typeof vi.fn<(input: Request) => Promise<Response>>>

beforeEach(() => {
  push.mockReset()
  toastSuccess.mockReset()
  uploadMock.mockReset()
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

function renderForm() {
  const client = makeQueryClient()
  render(
    <QueryClientProvider client={client}>
      <NewCaseForm />
    </QueryClientProvider>
  )
  return { user: userEvent.setup(), input: screen.getByTestId("file-input") as HTMLInputElement }
}

const pdf = (name = "referral_order.pdf", size = 4096) =>
  new File([new Uint8Array(size)], name, { type: "application/pdf" })
const exe = () => new File(["MZ"], "notes.exe", { type: "application/x-msdownload" })

/** Files dropped on the drop zone: the picker's accept filter does not apply to a drop. */
async function drop(files: File[]) {
  const zone = screen.getByRole("button", { name: /Drop the referral order/ })
  await act(async () => {
    fireEvent.drop(zone, { dataTransfer: { files, types: ["Files"] } })
  })
}

const blobUrl = (name: string) => `https://s.private.blob.vercel-storage.com/uploads/${name}`
const docs = () => screen.queryByRole("list", { name: "Documents" })
const row = (name: string) =>
  within(docs()!)
    .getAllByRole("listitem")
    .find((li) => li.textContent?.includes(name))!

describe("NewCaseForm: adding files", () => {
  it("lists valid files as Ready and invalid ones with the reason", async () => {
    renderForm()
    await drop([pdf(), exe()])

    expect(within(row("referral_order.pdf")).getByText("Ready")).toBeInTheDocument()
    expect(within(row("notes.exe")).getByText("Can't be used")).toBeInTheDocument()
    expect(
      within(row("notes.exe")).getByText(
        "notes.exe is not a supported type. Upload PDF, DOCX, PNG or JPG."
      )
    ).toBeInTheDocument()
  })

  it("blocks Start while a file can't be used, and says which", async () => {
    const { user } = renderForm()
    await drop([pdf(), exe()])
    await user.click(screen.getByRole("button", { name: "Start preparation" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Remove the file that can't be used: notes.exe."
    )
    expect(uploadMock).not.toHaveBeenCalled()
  })

  it("asks for a document when Start is pressed with none", async () => {
    const { user } = renderForm()
    await user.click(screen.getByRole("button", { name: "Start preparation" }))
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Add at least one document, or use a sample case."
    )
  })

  it("removes a file", async () => {
    const { user, input } = renderForm()
    await user.upload(input, [pdf()])
    await user.click(screen.getByRole("button", { name: "Remove referral_order.pdf" }))
    expect(docs()).not.toBeInTheDocument()
  })
})

describe("NewCaseForm: Start preparation", () => {
  it("uploads every file, creates the case, shows a toast and opens the case", async () => {
    uploadMock.mockImplementation(async (file: File, _type, onProgress) => {
      onProgress?.(70)
      return blobUrl(file.name)
    })
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_041" }, { status: 201 }))
    const { user, input } = renderForm()
    await user.upload(input, [pdf(), pdf("therapy_record.pdf", 10)])
    await user.type(screen.getByLabelText("Request date (as of)"), "2026-12-01")
    await user.click(screen.getByRole("button", { name: "Start preparation" }))

    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_041?start=1"))
    expect(uploadMock).toHaveBeenCalledTimes(2)
    expect(await fetchMock.mock.calls[0]![0].json()).toEqual({
      files: [
        { url: blobUrl("referral_order.pdf"), name: "referral_order.pdf" },
        { url: blobUrl("therapy_record.pdf"), name: "therapy_record.pdf" },
      ],
      as_of: "2026-12-01",
    })
    expect(toastSuccess).toHaveBeenCalledWith(
      "Preparation started for case_041",
      expect.any(Object)
    )
  })

  it("marks a failed file, keeps the uploaded one, and retries only the failed one", async () => {
    uploadMock.mockImplementation(async (file: File) => {
      if (file.name === "therapy_record.pdf") {
        throw new ApiError(503, "uploads_not_configured", "File uploads are not configured.")
      }
      return blobUrl(file.name)
    })
    const { user, input } = renderForm()
    await user.upload(input, [pdf(), pdf("therapy_record.pdf", 10)])
    await user.click(screen.getByRole("button", { name: "Start preparation" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "1 file did not upload. Retry it or remove it, then start again."
    )
    expect(within(row("therapy_record.pdf")).getByText("Not uploaded")).toBeInTheDocument()
    expect(
      within(row("therapy_record.pdf")).getByText("File uploads are not configured.")
    ).toBeInTheDocument()
    expect(within(row("referral_order.pdf")).getByText("Uploaded")).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()

    uploadMock.mockImplementation(async (file: File) => blobUrl(file.name))
    await user.click(screen.getByRole("button", { name: "Retry therapy_record.pdf" }))
    await waitFor(() =>
      expect(within(row("therapy_record.pdf")).getByText("Uploaded")).toBeInTheDocument()
    )
    expect(uploadMock).toHaveBeenCalledTimes(3) // 2 at first, then only the failed one

    fetchMock.mockResolvedValue(Response.json({ case_id: "case_042" }, { status: 201 }))
    await user.click(screen.getByRole("button", { name: "Start preparation" }))
    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_042?start=1"))
    expect(uploadMock).toHaveBeenCalledTimes(3) // nothing uploaded twice
  })

  it("shows the server's message when the case cannot be created", async () => {
    uploadMock.mockImplementation(async (file: File) => blobUrl(file.name))
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "bad_upload", message: "referral_order.pdf is not a real PDF." } },
        { status: 422 }
      )
    )
    const { user, input } = renderForm()
    await user.upload(input, [pdf()])
    await user.click(screen.getByRole("button", { name: "Start preparation" }))

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "referral_order.pdf is not a real PDF."
    )
    expect(push).not.toHaveBeenCalled()
    expect(screen.getByRole("button", { name: "Start preparation" })).toBeEnabled()
  })
})

describe("NewCaseForm: keyboard only", () => {
  it("reaches the drop zone, opens the picker, removes a file and starts", async () => {
    uploadMock.mockImplementation(async (file: File) => blobUrl(file.name))
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_043" }, { status: 201 }))
    const { user, input } = renderForm()
    const pick = vi.spyOn(input, "click")

    await user.tab()
    const dropZone = screen.getByRole("button", { name: /Drop the referral order/ })
    expect(dropZone).toHaveFocus()
    await user.keyboard("{Enter}")
    expect(pick).toHaveBeenCalledTimes(1)
    await user.keyboard(" ")
    expect(pick).toHaveBeenCalledTimes(2)

    await user.upload(input, [pdf(), pdf("extra.pdf", 10)])
    await user.tab()
    expect(screen.getByRole("button", { name: "Remove referral_order.pdf" })).toHaveFocus()
    await user.keyboard("{Enter}")
    // Focus moves to the next row's remove button.
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Remove extra.pdf" })).toHaveFocus()
    )

    await user.tab() // date
    expect(screen.getByLabelText("Request date (as of)")).toHaveFocus()
    await user.tab() // sample menu
    expect(screen.getByRole("button", { name: "Use a sample case" })).toHaveFocus()
    await user.tab()
    expect(screen.getByRole("button", { name: "Start preparation" })).toHaveFocus()
    await user.keyboard("{Enter}")
    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_043?start=1"))
  })

  it("picks a sample case from the menu with the arrow keys", async () => {
    fetchMock.mockResolvedValue(Response.json({ case_id: "case_044" }, { status: 201 }))
    const { user } = renderForm()
    screen.getByRole("button", { name: "Use a sample case" }).focus()
    await user.keyboard("{Enter}")
    const menu = await screen.findByRole("menu")
    const items = within(menu).getAllByRole("menuitem")
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining("case_001"),
      expect.stringContaining("case_026"),
      expect.stringContaining("case_008"),
    ])
    await user.keyboard("{ArrowDown}{Enter}")

    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_044?start=1"))
    expect(await fetchMock.mock.calls[0]![0].json()).toEqual({
      sample_case: "case_026",
      as_of: null,
    })
  })
})

describe("NewCaseForm: a sample from the Evaluation page", () => {
  function renderWithSample(sample: string) {
    render(
      <QueryClientProvider client={makeQueryClient()}>
        <NewCaseForm initialSample={sample} />
      </QueryClientProvider>
    )
    return userEvent.setup()
  }

  it("creates nothing until the reviewer uses the sample", async () => {
    const user = renderWithSample("case_019")
    expect(screen.getByText("case_019")).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()

    fetchMock.mockResolvedValue(Response.json({ case_id: "case_abc123" }, { status: 201 }))
    await user.click(screen.getByRole("button", { name: "Use this sample" }))

    await waitFor(() => expect(push).toHaveBeenCalledWith("/cases/case_abc123?start=1"))
    const body = await fetchMock.mock.calls[0]![0].json()
    expect(body).toEqual({ sample_case: "case_019", as_of: null })
  })

  it("shows no prefill without a sample", () => {
    renderForm()
    expect(screen.queryByRole("button", { name: "Use this sample" })).toBeNull()
  })
})
