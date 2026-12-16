import { describe, expect, it } from "vitest"

import {
  asOfSchema,
  fileProblem,
  formatBytes,
  resolveUploadType,
  validateSelection,
  type FileLike,
} from "./upload-validation"
import { MAX_UPLOAD_BYTES, MAX_UPLOAD_FILES } from "./uploads"

const DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
const f = (name: string, size = 1000, type = ""): FileLike => ({ name, size, type })

describe("file type", () => {
  it.each([
    ["referral_order.pdf", "application/pdf"],
    ["clinical_note.docx", DOCX],
    ["insurance_card.png", "image/png"],
    ["insurance_card.jpg", "image/jpeg"],
  ])("accepts %s (%s)", (name, type) => {
    expect(fileProblem(f(name, 1000, type))).toBeNull()
  })

  it("falls back to the extension when the browser gives no type", () => {
    expect(resolveUploadType(f("clinical_note.docx"))).toBe(DOCX)
    expect(resolveUploadType(f("CARD.JPEG"))).toBe("image/jpeg")
    expect(fileProblem(f("clinical_note.docx"))).toBeNull()
  })

  it("trusts a reported type over the extension", () => {
    expect(fileProblem(f("notes.pdf", 1000, "application/x-msdownload"))).toMatch(/not a supported/)
  })

  it.each([
    ["notes.exe", "application/x-msdownload"],
    ["insurance_card.heic", "image/heic"],
    ["scan.tiff", ""],
    ["README", ""],
  ])("refuses %s with a message that says what to upload", (name, type) => {
    expect(fileProblem(f(name, 1000, type))).toBe(
      `${name} is not a supported type. Upload PDF, DOCX, PNG or JPG.`
    )
  })
})

describe("file size and name", () => {
  it("refuses an empty file", () => {
    expect(fileProblem(f("a.pdf", 0, "application/pdf"))).toMatch(/is empty/)
  })

  it("accepts exactly 10 MB and refuses one byte more", () => {
    expect(fileProblem(f("a.pdf", MAX_UPLOAD_BYTES, "application/pdf"))).toBeNull()
    expect(fileProblem(f("a.pdf", MAX_UPLOAD_BYTES + 1, "application/pdf"))).toBe(
      "a.pdf is 10.0 MB. Files can be up to 10 MB."
    )
  })

  it("refuses names longer than 255 characters", () => {
    expect(fileProblem(f(`${"x".repeat(252)}.pdf`, 10, "application/pdf"))).toMatch(/too long/)
    expect(fileProblem(f(`${"x".repeat(251)}.pdf`, 10, "application/pdf"))).toBeNull()
  })

  it("formats sizes", () => {
    expect(formatBytes(512)).toBe("512 B")
    expect(formatBytes(412 * 1024)).toBe("412 KB")
    expect(formatBytes(1.2 * 1024 * 1024)).toBe("1.2 MB")
  })
})

describe("validateSelection (count and duplicates)", () => {
  const pdf = (i: number) => f(`doc_${i}.pdf`, 100 + i, "application/pdf")

  it("accepts up to 10 files and marks the 11th", () => {
    const eleven = Array.from({ length: MAX_UPLOAD_FILES + 1 }, (_, i) => pdf(i))
    const checked = validateSelection([], eleven)
    expect(checked.slice(0, 10).every((c) => c.error === null)).toBe(true)
    expect(checked[10]?.error).toBe("Only 10 files per case. Remove one to add doc_10.pdf.")
  })

  it("counts only valid files already in the list", () => {
    const current = [...Array.from({ length: 9 }, (_, i) => pdf(i)), f("bad.exe", 5, "x/y")]
    const checked = validateSelection(current, [pdf(20), pdf(21)])
    expect(checked[0]?.error).toBeNull()
    expect(checked[1]?.error).toMatch(/Only 10 files/)
  })

  it("keeps invalid files in the result with their reason, without using up the limit", () => {
    const checked = validateSelection([], [f("notes.exe", 10, "application/x-msdownload"), pdf(1)])
    expect(checked.map((c) => c.error === null)).toEqual([false, true])
  })

  it("skips a file already listed or picked twice (same name and size)", () => {
    const checked = validateSelection([pdf(1)], [pdf(1), pdf(2), pdf(2)])
    expect(checked.map((c) => c.file.name)).toEqual(["doc_2.pdf"])
  })

  it("keeps a same-named file with a different size", () => {
    const checked = validateSelection(
      [f("a.pdf", 10, "application/pdf")],
      [f("a.pdf", 11, "application/pdf")]
    )
    expect(checked).toHaveLength(1)
  })
})

describe("asOfSchema", () => {
  it.each(["", "2026-12-01", "2024-02-29"])("accepts %j", (value) => {
    expect(asOfSchema.safeParse(value).success).toBe(true)
  })

  it.each(["2026-13-01", "2025-02-29", "01/12/2026", "2026-1-1", "tomorrow"])(
    "refuses %j",
    (value) => {
      expect(asOfSchema.safeParse(value).success).toBe(false)
    }
  )
})
