"use server"

import { headers } from "next/headers"

import { passwordForgot, type ForgotPassword } from "@/lib/server/accounts"
import { clientIp } from "@/lib/server/backend"

/**
 * Server action for the public /forgot-password page (ACC-12). FastAPI answers the same for
 * every input, so the page cannot tell whether an account exists, and neither can this.
 * Never log what the person typed.
 */

const MAX_LENGTH = 254 // FastAPI's limit (an email address)

export async function requestPasswordReset(usernameOrEmail: unknown): Promise<ForgotPassword> {
  const typed = typeof usernameOrEmail === "string" ? usernameOrEmail.trim() : ""
  // Nothing to look up: answer as if it were sent, like FastAPI would for an unknown name.
  if (typed.length === 0 || typed.length > MAX_LENGTH) return { kind: "sent" }
  return passwordForgot(typed, clientIp(await headers()))
}
