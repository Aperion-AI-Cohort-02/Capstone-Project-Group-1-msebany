import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const putMock = vi.hoisted(() => vi.fn())
vi.mock("@vercel/blob/client", () => ({ put: putMock }))

import { blobPathname, uploadToBlob } from "./blob-upload"

let fetchMock: ReturnType<typeof vi.fn>

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
  putMock.mockReset()
})
afterEach(() => vi.unstubAllGlobals())

const file = new File(["%PDF-1.7"], "referral order (1).pdf", { type: "application/pdf" })

describe("blobPathname", () => {
  it("keeps safe characters only", () => {
    expect(blobPathname("referral order (1).pdf")).toBe("uploads/referral_order_1_.pdf")
    expect(blobPathname("")).toBe("uploads/document")
  })
})

describe("uploadToBlob", () => {
  it("asks /api/uploads for a token, then puts the file privately with progress", async () => {
    fetchMock.mockResolvedValue(Response.json({ type: "x", clientToken: "vercel_blob_client_s_t" }))
    putMock.mockImplementation(async (_p, _b, opts) => {
      opts.onUploadProgress({ loaded: 5, total: 10, percentage: 50 })
      return { url: "https://s.private.blob.vercel-storage.com/uploads/a.pdf" }
    })
    const progress = vi.fn()
    const url = await uploadToBlob(file, "application/pdf", progress)

    expect(url).toBe("https://s.private.blob.vercel-storage.com/uploads/a.pdf")
    const [tokenUrl, init] = fetchMock.mock.calls[0]!
    expect(tokenUrl).toBe("/api/uploads")
    expect(JSON.parse(init.body)).toEqual({
      type: "blob.generate-client-token",
      payload: { pathname: "uploads/referral_order_1_.pdf", clientPayload: null, multipart: false },
    })
    expect(putMock).toHaveBeenCalledWith(
      "uploads/referral_order_1_.pdf",
      file,
      expect.objectContaining({
        access: "private",
        token: "vercel_blob_client_s_t",
        contentType: "application/pdf",
      })
    )
    expect(progress).toHaveBeenCalledWith(50)
  })

  it("shows the token route's own message (e.g. uploads not configured)", async () => {
    fetchMock.mockResolvedValue(
      Response.json(
        { error: { code: "uploads_not_configured", message: "File uploads are not configured." } },
        { status: 503 }
      )
    )
    await expect(uploadToBlob(file, "application/pdf")).rejects.toMatchObject({
      code: "uploads_not_configured",
      message: "File uploads are not configured.",
    })
    expect(putMock).not.toHaveBeenCalled()
  })

  it("replaces the library's error with a plain one", async () => {
    fetchMock.mockResolvedValue(Response.json({ clientToken: "t" }))
    putMock.mockRejectedValue(new Error("Vercel Blob: store store_abc suspended"))
    await expect(uploadToBlob(file, "application/pdf")).rejects.toMatchObject({
      code: "upload_failed",
      message: "The upload did not finish. Check your connection and retry.",
    })
  })
})
