"use server"

import { AuthError } from "next-auth"

import { signIn } from "@/auth"
import { safeCallbackUrl } from "@/lib/auth/callback-url"
import { loginSchema, type LoginValues } from "@/lib/auth/login-schema"
import { authSource } from "@/lib/auth/session-token"

export type LoginResult = { error: string } | undefined

const INVALID_LOGIN = "Username or password is incorrect. Check both and try again."

/** The admin hint names what to check for the sign-in source in use. */
function unavailable(): string {
  const check =
    authSource() === "backend"
      ? "AUTH_SECRET, BACKEND_URL and the backend"
      : "AUTH_SECRET and DEMO_USERS"
  return `Sign-in is not available right now. Ask your administrator to check ${check}.`
}

/** Signs in and redirects; returns a message the form shows when it fails. */
export async function login(values: LoginValues, callbackUrl: string | null): Promise<LoginResult> {
  const parsed = loginSchema.safeParse(values)
  if (!parsed.success) return { error: "Enter your username and password." }
  try {
    await signIn("credentials", { ...parsed.data, redirectTo: safeCallbackUrl(callbackUrl) })
  } catch (error) {
    if (error instanceof AuthError) {
      return {
        // A wrong username or password, and every backend refusal (locked, disabled, unknown:
        // one 401), is CredentialsSignin; a backend that cannot answer is any other AuthError.
        error: error.type === "CredentialsSignin" ? INVALID_LOGIN : unavailable(),
      }
    }
    throw error // the redirect after a successful sign-in
  }
  return undefined
}
