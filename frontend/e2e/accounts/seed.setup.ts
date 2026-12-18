import { expect, test as setup } from "@playwright/test"
import bcrypt from "bcryptjs"
import { mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"

import {
  accountsCli,
  accountsFile,
  apiAs,
  authFile,
  choosePassword,
  createAccount,
  DIR,
  newPassword,
  signIn,
  takeNewAddress,
  type Account,
  type Role,
} from "./support"

/**
 * Seeds the fresh database with the accounts command line, then saves each role's signed-in
 * state (storageState) for the specs:
 *   admin     create-admin prints a one-time set-password link; the browser sets the password.
 *   reviewer  import-demo-users, with DEMO_USERS holding a bcrypt hash made for this run.
 *   viewer    the CLI has no viewer role: the admin invites one, as the admin screen does.
 * Passwords are random per run and live only in the run's temp folder.
 */

setup.describe.configure({ mode: "serial" })

const accounts: Partial<Record<Role, Account>> = {}

setup("admin from create-admin", async ({ page }) => {
  const username = "e2e-admin"
  const email = "e2e-admin@example.org"
  const out = accountsCli([
    "create-admin",
    "--username",
    username,
    "--display-name",
    "E2E Admin",
    "--email",
    email,
  ])
  const link = out.match(/https?:\/\/\S+#t=[A-Za-z0-9_-]+/)?.[0]
  expect(link, out).toBeTruthy()

  const password = newPassword()
  await takeNewAddress(page)
  await choosePassword(page, link!, password, "Create account")
  await page.waitForURL(/\/login\?.*reason=ready/)
  await signIn(page, username, password)
  await saveState(page, "admin")
  accounts.admin = { id: await myId(page), username, password, email }
})

setup("reviewer from import-demo-users", async ({ page }) => {
  const username = "e2e-reviewer"
  const password = newPassword()
  const out = accountsCli(["import-demo-users"], {
    DEMO_USERS: `${username}:${bcrypt.hashSync(password, 10)}`,
  })
  expect(out).toContain(`imported: ${username}`)

  await takeNewAddress(page)
  await signIn(page, username, password)
  await saveState(page, "reviewer")
  accounts.reviewer = { id: await myId(page), username, password, email: "" }
})

setup("viewer invited by the admin", async ({ page }) => {
  const admin = await apiAs("admin")
  const viewer = await createAccount(admin, page, "viewer")
  await admin.dispose()

  await takeNewAddress(page)
  await signIn(page, viewer.username, viewer.password)
  await saveState(page, "viewer")
  accounts.viewer = viewer

  mkdirSync(DIR, { recursive: true })
  writeFileSync(accountsFile, JSON.stringify(accounts, null, 2), "utf-8")
})

async function saveState(page: import("@playwright/test").Page, role: Role) {
  mkdirSync(path.dirname(authFile(role)), { recursive: true })
  await page.context().storageState({ path: authFile(role) })
}

/** The signed-in person's id, from GET /me through the proxy. */
async function myId(page: import("@playwright/test").Page): Promise<string> {
  const res = await page.request.get("/api/me")
  expect(res.ok(), await res.text()).toBe(true)
  return ((await res.json()) as { id: string }).id
}
