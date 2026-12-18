import "server-only"

import { verifyDemoUser } from "@/lib/auth/demo-users"
import { loginSchema } from "@/lib/auth/login-schema"
import { authSource, type SignedInUser } from "@/lib/auth/session-token"
import { backendLogin } from "@/lib/server/accounts"
import { clientIp } from "@/lib/server/backend"

/**
 * The Credentials provider's check. AUTH_SOURCE=demo (default): DEMO_USERS, every user a
 * reviewer. AUTH_SOURCE=backend: FastAPI /internal/auth/login (users table, lockout, rate
 * limit by X-Client-IP). Returns null for a wrong username or password, which Auth.js turns
 * into CredentialsSignin (the form's "incorrect" message); throws when the backend cannot
 * decide (the form's "not available" message).
 */
export async function authorizeCredentials(
  credentials: unknown,
  request: Request | undefined,
  env: NodeJS.ProcessEnv = process.env
): Promise<SignedInUser | null> {
  const parsed = loginSchema.safeParse(credentials)
  if (!parsed.success) return null
  const { username, password } = parsed.data

  if (authSource(env) === "backend") {
    const user = await backendLogin(username, password, clientIp(request?.headers), env)
    if (!user) return null
    return {
      id: user.id,
      name: user.username,
      displayName: user.displayName,
      role: user.role,
      sessionVersion: user.sessionVersion,
    }
  }

  const demo = await verifyDemoUser(username, password, env.DEMO_USERS)
  return demo ? { id: demo.id, name: demo.name, displayName: demo.name, role: "reviewer" } : null
}
