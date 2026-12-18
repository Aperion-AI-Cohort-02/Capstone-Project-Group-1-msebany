import { handleUpload, type HandleUploadBody } from "@vercel/blob/client"

import { auth } from "@/auth"
import { canCreateCases } from "@/lib/auth/roles"
import { errorResponse } from "@/lib/server/backend"
import {
  ALLOWED_UPLOAD_TYPES,
  MAX_UPLOAD_BYTES,
  MAX_UPLOAD_NAME_LENGTH,
  UPLOAD_TOKEN_TTL_MS,
} from "@/lib/uploads"

/**
 * POST /api/uploads: short-lived Vercel Blob client-upload tokens for signed-in users whose
 * role may create cases (cases:create). This route never reaches FastAPI, so it checks the
 * role itself (from the session, re-checked with the backend every few minutes).
 * The browser uploads the file straight to Blob with the token, then sends the Blob URL to
 * POST /api/cases; the backend fetches it and checks the bytes. BLOB_READ_WRITE_TOKEN stays on
 * the server (handleUpload reads it from the environment).
 *
 * Only token requests are served: there is no onUploadCompleted webhook (it would arrive
 * without a session, and the case is created from the URL anyway).
 */
export async function POST(request: Request): Promise<Response> {
  const session = await auth()
  if (!session?.user?.name) return errorResponse(401, "not_signed_in", "Please sign in again.")
  if (!canCreateCases(session.user.role)) {
    return errorResponse(403, "forbidden", "Your role does not allow this.")
  }

  if (!process.env.BLOB_READ_WRITE_TOKEN) {
    return errorResponse(503, "uploads_not_configured", "File uploads are not configured.")
  }

  let body: HandleUploadBody
  try {
    body = (await request.json()) as HandleUploadBody
  } catch {
    return errorResponse(400, "invalid_request", "The upload request is not valid.")
  }
  if (body?.type !== "blob.generate-client-token") {
    return errorResponse(400, "invalid_request", "The upload request is not valid.")
  }

  try {
    const result = await handleUpload({
      request,
      body,
      onBeforeGenerateToken: async (pathname) => {
        if (!pathname || pathname.length > MAX_UPLOAD_NAME_LENGTH) {
          throw new Error("invalid pathname")
        }
        return {
          allowedContentTypes: [...ALLOWED_UPLOAD_TYPES],
          maximumSizeInBytes: MAX_UPLOAD_BYTES,
          addRandomSuffix: true,
          allowOverwrite: false,
          validUntil: Date.now() + UPLOAD_TOKEN_TTL_MS,
        }
      },
    })
    return Response.json(result)
  } catch {
    // Never echo the library's message: it can name the store or the token's problem.
    return errorResponse(400, "upload_token_refused", "The upload could not be prepared.")
  }
}
