"use server"

import { headers } from "next/headers"

import { PASSWORD_MAX_LENGTH } from "@/lib/auth/password-rules"
import { resetAccept, resetCheck, type InviteAccept, type InviteCheck } from "@/lib/server/accounts"
import { clientIp } from "@/lib/server/backend"

/**
 * Server actions for the public /reset-password page (ACC-12). The browser sends the token read
 * from the link's fragment; these call FastAPI's /internal/auth/password/reset* with the API
 * key. A reset never signs anyone in. Never log the token or the password.
 */

const TOKEN_MAX = 256 // FastAPI's limit; a real token is 43 characters

function usableToken(token: unknown): token is string {
  return typeof token === "string" && token.length > 0 && token.length <= TOKEN_MAX
}

async function ip(): Promise<string> {
  return clientIp(await headers())
}

export async function checkResetLink(token: unknown): Promise<InviteCheck> {
  if (!usableToken(token)) return { kind: "invalid" }
  return resetCheck(token, await ip())
}

export async function resetPassword(token: unknown, password: unknown): Promise<InviteAccept> {
  if (!usableToken(token)) return { kind: "invalid" }
  if (typeof password !== "string" || password.length === 0) {
    return { kind: "weak", reason: "too_short", message: "Enter a password." }
  }
  if (password.length > 4 * PASSWORD_MAX_LENGTH) {
    // Caught here so FastAPI's size limit never turns into "not available".
    return {
      kind: "weak",
      reason: "too_long",
      message: `Use at most ${PASSWORD_MAX_LENGTH} characters.`,
    }
  }
  return resetAccept(token, password, await ip())
}
