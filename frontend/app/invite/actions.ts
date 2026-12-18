"use server"

import { headers } from "next/headers"

import { PASSWORD_MAX_LENGTH } from "@/lib/auth/password-rules"
import {
  inviteAccept,
  inviteCheck,
  type InviteAccept,
  type InviteCheck,
} from "@/lib/server/accounts"
import { clientIp } from "@/lib/server/backend"

/**
 * Server actions for the public /invite page (ACC-11). The browser sends the token read from
 * the link's fragment; these call FastAPI's /internal/auth/invite/* with the API key. Nobody is
 * signed in here, and accepting never signs anyone in. Never log the token or the password.
 */

const TOKEN_MAX = 256 // FastAPI's limit; a real token is 43 characters

function usableToken(token: unknown): token is string {
  return typeof token === "string" && token.length > 0 && token.length <= TOKEN_MAX
}

async function ip(): Promise<string> {
  return clientIp(await headers())
}

export async function checkInvite(token: unknown): Promise<InviteCheck> {
  if (!usableToken(token)) return { kind: "invalid" }
  return inviteCheck(token, await ip())
}

export async function acceptInvite(token: unknown, password: unknown): Promise<InviteAccept> {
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
  return inviteAccept(token, password, await ip())
}
