import "server-only"

import bcrypt from "bcryptjs"

/**
 * Demo reviewer logins from the DEMO_USERS environment variable (server-only):
 *   DEMO_USERS=reviewer1:<bcrypt-hash>,reviewer2:<bcrypt-hash>
 * Only bcrypt hashes are stored, never passwords. Make a hash with:
 *   node -e "console.log(require('bcryptjs').hashSync(process.argv[1], 12))" 'password'
 */

export type DemoUser = { id: string; name: string }

const USERNAME = /^[A-Za-z0-9._-]{1,64}$/
const BCRYPT = /^\$2[aby]\$\d{2}\$[./A-Za-z0-9]{53}$/

// Compared against when the username is unknown, so a wrong username and a wrong password
// take the same time. Hash of a random string nobody knows (not a credential).
const DUMMY_HASH = "$2b$12$sPUjNlsmAiEOZytqtU3xzeCbU1fvVPFnP/Zu6j.yhxj/6MFyVOms." // gitleaks:allow

/** username -> bcrypt hash. Malformed entries are skipped (never logged: they may hold a
 * pasted password by mistake). */
export function parseDemoUsers(raw: string | undefined): Map<string, string> {
  const users = new Map<string, string>()
  for (const entry of (raw ?? "").split(",")) {
    const trimmed = entry.trim()
    const colon = trimmed.indexOf(":")
    if (colon <= 0) continue
    const name = trimmed.slice(0, colon)
    const hash = trimmed.slice(colon + 1)
    if (USERNAME.test(name) && BCRYPT.test(hash)) users.set(name, hash)
  }
  return users
}

/** The user when username and password match a DEMO_USERS entry, otherwise null. */
export async function verifyDemoUser(
  username: string,
  password: string,
  raw: string | undefined = process.env.DEMO_USERS
): Promise<DemoUser | null> {
  const hash = parseDemoUsers(raw).get(username)
  const ok = await bcrypt.compare(password, hash ?? DUMMY_HASH)
  return ok && hash ? { id: username, name: username } : null
}
