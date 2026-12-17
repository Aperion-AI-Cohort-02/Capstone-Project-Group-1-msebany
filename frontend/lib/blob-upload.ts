import { put } from "@vercel/blob/client"

import { ApiError, API_BASE, apiFetch, toApiError } from "@/lib/api/client"

/**
 * Uploads one file straight from the browser to Vercel Blob (client upload, private store).
 * The token comes from our own route (app/api/uploads/route.ts). We ask for it ourselves, with
 * the same body @vercel/blob's upload() sends, because upload() replaces the route's message
 * ("File uploads are not configured.", "Please sign in again.") with a generic one.
 */
export type UploadProgress = (percentage: number) => void

const TOKEN_EVENT = "blob.generate-client-token"
const UPLOAD_FAILED = "The upload did not finish. Check your connection and retry."

/** A Blob pathname from a file name: safe characters only (the server adds a random suffix). */
export function blobPathname(name: string): string {
  const safe = name.replace(/[^A-Za-z0-9._-]+/g, "_").slice(-120) || "document"
  return `uploads/${safe}`
}

async function clientToken(pathname: string, signal?: AbortSignal): Promise<string> {
  const response = await apiFetch(`${API_BASE}/uploads`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({
      type: TOKEN_EVENT,
      payload: { pathname, clientPayload: null, multipart: false },
    }),
    signal,
  })
  const body: unknown = await response.json().catch(() => null)
  if (!response.ok) throw toApiError(response, body)
  const token = (body as { clientToken?: unknown } | null)?.clientToken
  if (typeof token !== "string") {
    throw new ApiError(response.status, "upload_token_refused", "The upload could not be prepared.")
  }
  return token
}

/** Resolves with the Blob URL; rejects with an ApiError whose message can be shown as is. */
export async function uploadToBlob(
  file: File,
  contentType: string,
  onProgress?: UploadProgress,
  signal?: AbortSignal
): Promise<string> {
  const pathname = blobPathname(file.name)
  const token = await clientToken(pathname, signal)
  try {
    const result = await put(pathname, file, {
      access: "private",
      token,
      contentType,
      abortSignal: signal,
      onUploadProgress: onProgress ? ({ percentage }) => onProgress(percentage) : undefined,
    })
    return result.url
  } catch (e) {
    if (signal?.aborted) throw e
    // Never show the library's message: it can name the store or the token's problem.
    throw new ApiError(0, "upload_failed", UPLOAD_FAILED)
  }
}
