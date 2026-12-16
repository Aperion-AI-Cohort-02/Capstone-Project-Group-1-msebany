"use server"

import { AuthError } from "next-auth"

import { signIn } from "@/auth"
import { safeCallbackUrl } from "@/lib/auth/callback-url"
import { loginSchema, type LoginValues } from "@/lib/auth/login-schema"

export type LoginResult = { error: string } | undefined

/** Signs in and redirects; returns a message the form shows when it fails. */
export async function login(values: LoginValues, callbackUrl: string | null): Promise<LoginResult> {
  const parsed = loginSchema.safeParse(values)
  if (!parsed.success) return { error: "Enter your username and password." }
  try {
    await signIn("credentials", { ...parsed.data, redirectTo: safeCallbackUrl(callbackUrl) })
  } catch (error) {
    if (error instanceof AuthError) {
      return {
        error:
          error.type === "CredentialsSignin"
            ? "Username or password is incorrect. Check both and try again."
            : "Sign-in is not available right now. Ask your administrator to check AUTH_SECRET and DEMO_USERS.",
      }
    }
    throw error // the redirect after a successful sign-in
  }
  return undefined
}
