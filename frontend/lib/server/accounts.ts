import "server-only"

import { backendConfig, type BackendConfig } from "@/lib/server/backend"

/**
 * Server-to-server calls to FastAPI's sign-in routes (/internal/auth/*, ACC-05), used by
 * Auth.js when AUTH_SOURCE=backend. They carry X-API-Key, so they run on the Next.js server
 * only; the browser proxy refuses the "internal" segment. Passwords are sent once, in the
 * body, and never logged.
 */

export type BackendUser = {
  id: string
  username: string
  displayName: string
  role: string
  sessionVersion: number
}

export type SessionCheck =
  | { kind: "active"; role: string; displayName: string; username: string }
  | { kind: "revoked" }
  | { kind: "unavailable" }

/** Thrown when sign-in cannot be decided (backend down, misconfigured, rate limited). */
export class BackendSignInError extends Error {
  constructor(readonly status: number) {
    super(`Sign-in backend unavailable (HTTP ${status})`)
    this.name = "BackendSignInError"
  }
}

const TIMEOUT_MS = 10_000
function post(config: BackendConfig, path: string, body: unknown, ip?: string) {
  const headers: Record<string, string> = {
    "content-type": "application/json",
    accept: "application/json",
    "X-API-Key": config.apiKey,
  }
  if (ip) headers["X-Client-IP"] = ip
  return fetch(`${config.url}${path}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    cache: "no-store",
    redirect: "manual",
    signal: AbortSignal.timeout(TIMEOUT_MS),
  })
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null
}

/** The user when the backend accepts the password; null for every refusal (one 401 for
 * all of them); throws BackendSignInError when it cannot say (so the form shows "not
 * available" instead of "incorrect"). */
export async function backendLogin(
  username: string,
  password: string,
  ip: string,
  env: NodeJS.ProcessEnv = process.env
): Promise<BackendUser | null> {
  const config = backendConfig(env)
  if (!config) throw new BackendSignInError(503)
  let response: Response
  try {
    response = await post(config, "/internal/auth/login", { username, password }, ip)
  } catch {
    throw new BackendSignInError(502)
  }
  if (response.status === 401) return null
  if (!response.ok) throw new BackendSignInError(response.status)
  const body: unknown = await response.json().catch(() => null)
  if (
    !isRecord(body) ||
    typeof body.id !== "string" ||
    typeof body.username !== "string" ||
    typeof body.display_name !== "string" ||
    typeof body.role !== "string" ||
    typeof body.session_version !== "number"
  ) {
    throw new BackendSignInError(502)
  }
  return {
    id: body.id,
    username: body.username,
    displayName: body.display_name,
    role: body.role,
    sessionVersion: body.session_version,
  }
}

/** Is this session still valid? "unavailable" when the backend cannot answer: the caller
 * keeps the session and asks again next time (every API call is checked by FastAPI anyway). */
export async function checkSession(
  userId: string,
  sessionVersion: number,
  env: NodeJS.ProcessEnv = process.env
): Promise<SessionCheck> {
  const config = backendConfig(env)
  if (!config) return { kind: "unavailable" }
  let response: Response
  try {
    response = await post(config, "/internal/auth/session", {
      user_id: userId,
      session_version: sessionVersion,
    })
  } catch {
    return { kind: "unavailable" }
  }
  if (response.status === 401) return { kind: "revoked" }
  if (!response.ok) return { kind: "unavailable" }
  const body: unknown = await response.json().catch(() => null)
  if (
    !isRecord(body) ||
    typeof body.role !== "string" ||
    typeof body.display_name !== "string" ||
    typeof body.username !== "string"
  ) {
    return { kind: "unavailable" }
  }
  return {
    kind: "active",
    role: body.role,
    displayName: body.display_name,
    username: body.username,
  }
}
