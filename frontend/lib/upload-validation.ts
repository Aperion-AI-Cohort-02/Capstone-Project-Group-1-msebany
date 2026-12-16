import { z } from "zod"

import {
  ALLOWED_UPLOAD_LABEL,
  ALLOWED_UPLOAD_TYPES,
  MAX_UPLOAD_BYTES,
  MAX_UPLOAD_FILES,
  MAX_UPLOAD_NAME_LENGTH,
} from "@/lib/uploads"

/**
 * Browser-side checks for the upload form (wireframe 2). A first gate only: /api/uploads and the
 * backend (service/uploads.py, magic bytes) check every file again.
 */

/** What the form knows about a picked file; a File satisfies it. */
export type FileLike = { name: string; size: number; type: string }

type AllowedType = (typeof ALLOWED_UPLOAD_TYPES)[number]

/** Some browsers (notably on Windows) report "" for .docx; fall back to the extension then. */
const TYPE_BY_EXTENSION: Record<string, AllowedType> = {
  pdf: "application/pdf",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
}

const ALLOWED = new Set<string>(ALLOWED_UPLOAD_TYPES)

function extensionOf(name: string): string {
  const dot = name.lastIndexOf(".")
  return dot > 0 ? name.slice(dot + 1).toLowerCase() : ""
}

/** The allowed content type for a file, or null when it is not one we accept. */
export function resolveUploadType(file: FileLike): AllowedType | null {
  if (file.type) return ALLOWED.has(file.type) ? (file.type as AllowedType) : null
  return TYPE_BY_EXTENSION[extensionOf(file.name)] ?? null
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

const MAX_MB = MAX_UPLOAD_BYTES / (1024 * 1024)

export const uploadFileSchema = z
  .object({
    name: z.string(),
    size: z.number(),
    type: z.string(),
  })
  .superRefine((file, ctx) => {
    if (file.name.length === 0 || file.name.length > MAX_UPLOAD_NAME_LENGTH) {
      ctx.addIssue({
        code: "custom",
        message: `The file name is too long. Rename it to at most ${MAX_UPLOAD_NAME_LENGTH} characters.`,
      })
      return
    }
    if (!resolveUploadType(file)) {
      ctx.addIssue({
        code: "custom",
        message: `${file.name} is not a supported type. Upload ${ALLOWED_UPLOAD_LABEL}.`,
      })
      return
    }
    if (file.size <= 0) {
      ctx.addIssue({ code: "custom", message: `${file.name} is empty. Choose the full document.` })
      return
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      ctx.addIssue({
        code: "custom",
        message: `${file.name} is ${formatBytes(file.size)}. Files can be up to ${MAX_MB} MB.`,
      })
    }
  })

/** The first problem with a file, or null when it can be uploaded. */
export function fileProblem(file: FileLike): string | null {
  const result = uploadFileSchema.safeParse({ name: file.name, size: file.size, type: file.type })
  return result.success ? null : (result.error.issues[0]?.message ?? "This file cannot be used.")
}

export type CheckedFile<F extends FileLike = FileLike> = { file: F; error: string | null }

/**
 * Checks newly picked files against the ones already in the list. A file with the same name
 * and size as one already listed (or picked twice) is skipped. Valid files beyond the
 * 10-file limit are kept in the list but marked, so the reviewer sees what was left out.
 */
export function validateSelection<F extends FileLike>(
  current: readonly FileLike[],
  incoming: readonly F[]
): CheckedFile<F>[] {
  const seen = new Set(current.map((f) => `${f.name}\u0000${f.size}`))
  let validCount = current.filter((f) => fileProblem(f) === null).length
  const out: CheckedFile<F>[] = []
  for (const file of incoming) {
    const key = `${file.name}\u0000${file.size}`
    if (seen.has(key)) continue
    seen.add(key)
    let error = fileProblem(file)
    if (error === null) {
      if (validCount >= MAX_UPLOAD_FILES) {
        error = `Only ${MAX_UPLOAD_FILES} files per case. Remove one to add ${file.name}.`
      } else {
        validCount += 1
      }
    }
    out.push({ file, error })
  }
  return out
}

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

/** Request date ("as of"), as the native date input gives it: "" (none) or YYYY-MM-DD. */
export const asOfSchema = z.union([
  z.literal(""),
  z
    .string()
    .regex(ISO_DATE, "Enter the date as YYYY-MM-DD.")
    .refine((value) => {
      const d = new Date(`${value}T00:00:00Z`)
      return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === value
    }, "Enter a real calendar date."),
])
