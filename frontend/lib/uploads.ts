/**
 * Upload limits, shared by the Blob token route (app/api/uploads/route.ts) and the upload form.
 * They match the backend (src/priorauth/service/uploads.py), which checks every file's bytes
 * again when the case is created: these limits are a first gate, not the only one.
 */
export const MAX_UPLOAD_BYTES = 10 * 1024 * 1024
export const MAX_UPLOAD_FILES = 10
export const MAX_UPLOAD_NAME_LENGTH = 255
/** How long a client upload token stays valid. */
export const UPLOAD_TOKEN_TTL_MS = 10 * 60 * 1000

export const ALLOWED_UPLOAD_TYPES = [
  "application/pdf",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "image/png",
  "image/jpeg",
] as const

export const ALLOWED_UPLOAD_LABEL = "PDF, DOCX, PNG or JPG"
