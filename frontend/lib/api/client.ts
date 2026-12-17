import createClient from "openapi-fetch"

import type { components, paths } from "./schema"

/**
 * The browser's only way to the backend: typed calls to the Next.js /api route handlers
 * (app/api/[...path]/route.ts), which add the API key and the reviewer on the server.
 * Types come from schema.d.ts (npm run gen:api); never call BACKEND_URL from the browser.
 */
export const API_BASE = "/api"

// openapi-fetch builds a Request, and Node's Request (tests, SSR) refuses relative URLs, so
// "/api" is resolved against the page's own origin when there is one. Same origin either way.
export const api = createClient<paths>({
  baseUrl: typeof window === "undefined" ? API_BASE : `${window.location.origin}${API_BASE}`,
  // Looked up per call (not captured once at import), so tests can stub fetch.
  fetch: (request) => globalThis.fetch(request),
})

export type Schemas = components["schemas"]
export type CaseList = Schemas["CaseList"]
export type CaseSummary = Schemas["CaseSummary"]
export type CaseKpis = Schemas["CaseKpis"]
export type RunStatusResponse = Schemas["RunStatusResponse"]
export type CaseDetail = Schemas["CaseDetail"]
export type ApprovalRequest = Schemas["ApprovalRequest"]
export type CreateCaseRequest = Schemas["CreateCaseRequest"]
export type InjectionFlags = Schemas["InjectionFlags"]
export type InjectionFlag = Schemas["InjectionFlag"]

/** Every backend (and proxy) error is {"error": {"code", "message"}} (api/errors.py). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string
  ) {
    super(message)
    this.name = "ApiError"
  }
}

/** An ApiError from a failed response and its parsed body (whatever shape it has). */
export function toApiError(response: Response, body: unknown): ApiError {
  const err = (body as { error?: { code?: unknown; message?: unknown } } | null)?.error
  if (err && typeof err.code === "string" && typeof err.message === "string") {
    return new ApiError(response.status, err.code, err.message)
  }
  return new ApiError(
    response.status,
    "http_error",
    `The request failed (HTTP ${response.status}). Please try again.`
  )
}

/** openapi-fetch result → data, or throw an ApiError (for TanStack Query). */
export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    throw toApiError(result.response, result.error)
  }
  return result.data as T
}
