// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

const authMock = vi.hoisted(() => vi.fn())
const handleUploadMock = vi.hoisted(() => vi.fn())
vi.mock("@/auth", () => ({ auth: authMock }))
vi.mock("@vercel/blob/client", () => ({ handleUpload: handleUploadMock }))

import { POST } from "./route"

const TOKEN_BODY = {
  type: "blob.generate-client-token",
  payload: { pathname: "referral.pdf", clientPayload: null, multipart: false },
}

function post(body: unknown) {
  return new Request("http://localhost:3000/api/uploads", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: typeof body === "string" ? body : JSON.stringify(body),
  })
}

beforeEach(() => {
  vi.stubEnv("BLOB_READ_WRITE_TOKEN", "vercel_blob_rw_test_0123456789") // gitleaks:allow (fake)
  authMock.mockResolvedValue({ user: { name: "reviewer1", role: "reviewer" } })
  handleUploadMock.mockResolvedValue({ type: "blob.generate-client-token", clientToken: "tok" })
})

afterEach(() => {
  vi.unstubAllEnvs()
  authMock.mockReset()
  handleUploadMock.mockReset()
})

describe("POST /api/uploads", () => {
  it("refuses requests without a session", async () => {
    authMock.mockResolvedValue(null)
    const res = await POST(post(TOKEN_BODY))
    expect(res.status).toBe(401)
    expect(handleUploadMock).not.toHaveBeenCalled()
  })

  it.each(["viewer", "unknown-role", undefined])(
    "refuses role %s with 403 forbidden (no cases:create)",
    async (role) => {
      authMock.mockResolvedValue({ user: { name: "guest1", role } })
      const res = await POST(post(TOKEN_BODY))
      expect(res.status).toBe(403)
      expect(await res.json()).toEqual({
        error: { code: "forbidden", message: "Your role does not allow this." },
      })
      expect(handleUploadMock).not.toHaveBeenCalled()
    }
  )

  it("serves an admin (admins may also create cases)", async () => {
    authMock.mockResolvedValue({ user: { name: "admin", role: "admin" } })
    expect((await POST(post(TOKEN_BODY))).status).toBe(200)
  })

  it("issues tokens limited to PDF, DOCX, PNG, JPEG and 10 MB", async () => {
    const res = await POST(post(TOKEN_BODY))
    expect(res.status).toBe(200)
    expect(await res.json()).toEqual({ type: "blob.generate-client-token", clientToken: "tok" })

    const { onBeforeGenerateToken } = handleUploadMock.mock.calls[0]![0]
    const before = Date.now()
    const options = await onBeforeGenerateToken("referral.pdf", null, false)
    expect(options.allowedContentTypes).toEqual([
      "application/pdf",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "image/png",
      "image/jpeg",
    ])
    expect(options.maximumSizeInBytes).toBe(10 * 1024 * 1024)
    expect(options.addRandomSuffix).toBe(true)
    expect(options.allowOverwrite).toBe(false)
    expect(options.validUntil).toBeGreaterThan(before)
    expect(options.validUntil).toBeLessThanOrEqual(before + 60 * 60 * 1000)
  })

  it("rejects overlong pathnames", async () => {
    await POST(post(TOKEN_BODY))
    const { onBeforeGenerateToken } = handleUploadMock.mock.calls[0]![0]
    await expect(onBeforeGenerateToken("a".repeat(256), null, false)).rejects.toThrow()
  })

  it("serves token requests only (no upload-completed webhook)", async () => {
    const res = await POST(post({ type: "blob.upload-completed", payload: {} }))
    expect(res.status).toBe(400)
    expect(handleUploadMock).not.toHaveBeenCalled()
  })

  it("answers 400 for a body that is not JSON", async () => {
    const res = await POST(post("not json"))
    expect(res.status).toBe(400)
  })

  it("hides the library's error message", async () => {
    handleUploadMock.mockRejectedValue(new Error("store xyz: token vercel_blob_rw_… invalid"))
    const res = await POST(post(TOKEN_BODY))
    expect(res.status).toBe(400)
    expect(await res.text()).not.toContain("vercel_blob_rw")
  })

  it("answers 503 when Blob is not configured", async () => {
    vi.stubEnv("BLOB_READ_WRITE_TOKEN", "")
    const res = await POST(post(TOKEN_BODY))
    expect(res.status).toBe(503)
  })
})
