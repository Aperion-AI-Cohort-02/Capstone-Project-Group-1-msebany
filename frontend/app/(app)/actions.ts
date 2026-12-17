"use server"

import { signOut } from "@/auth"

export async function signOutAction() {
  await signOut({ redirectTo: "/login" })
}

/** The session ended elsewhere (revoked, or ended at the periodic re-check): clear the cookie
 * and open the sign-in page with "Your session has ended" (lib/api/client.ts onSessionEnded). */
export async function endSessionAction() {
  await signOut({ redirectTo: "/login?reason=ended" })
}
