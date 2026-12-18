"use server"

import { signOut, updateSession } from "@/auth"

export async function signOutAction() {
  await signOut({ redirectTo: "/login" })
}

/** The session ended elsewhere (revoked, or ended at the periodic re-check): clear the cookie
 * and open the sign-in page with "Your session has ended" (lib/api/client.ts onSessionEnded). */
export async function endSessionAction() {
  await signOut({ redirectTo: "/login?reason=ended" })
}

/** My account saved a new display name: re-check the session now, so the user menu shows it at
 * once instead of within 5 minutes. Nothing from the browser goes into the token. */
export async function refreshSessionAction() {
  await updateSession({})
}
