import { expect, request, type APIRequestContext, type Page } from "@playwright/test"
import { spawnSync } from "node:child_process"
import { randomBytes, randomInt } from "node:crypto"
import { readdirSync, readFileSync } from "node:fs"
import path from "node:path"

import { backendEnv, PYTHON } from "../../playwright.accounts.config"

/**
 * Helpers for the account specs (guide ch. 13). Everything talks to the real servers started by
 * playwright.accounts.config.ts; nothing is mocked.
 */

export const DIR = process.env.E2E_ACCOUNTS_DIR!
export const BASE_URL = "http://localhost:3100"
export const INVALID_LOGIN = "Username or password is incorrect. Check both and try again."
export const SESSION_ENDED = "Your session has ended. Please sign in again."

export type Role = "admin" | "reviewer" | "viewer"
export type Account = { id: string; username: string; password: string; email: string }

/** Signed-in browser state of the seeded accounts (seed.setup.ts). */
export const authFile = (role: Role) => path.join(DIR, "auth", `${role}.json`)
const accountsFile = path.join(DIR, "accounts.json")

export function seededAccounts(): Record<Role, Account> {
  return JSON.parse(readFileSync(accountsFile, "utf-8"))
}
export { accountsFile }

/** A password the backend accepts: 32 random characters, no name in it. */
export const newPassword = () => randomBytes(24).toString("base64url")

/** A unique username (and email) per call, so specs never depend on each other's users. */
export function uniqueName(prefix: string): string {
  return `${prefix}-${randomBytes(4).toString("hex")}`
}

/**
 * A browser address of its own (x-forwarded-for, which the Next.js server passes to FastAPI as
 * X-Client-IP). Sign-in, invite and forgot-password are rate-limited per address; one address per
 * test (or per attempt in the lockout test) keeps the specs within the limits, as separate
 * people's browsers would be.
 */
export function newAddress(): string {
  return `10.${randomInt(256)}.${randomInt(256)}.${randomInt(1, 255)}`
}

export async function takeNewAddress(page: Page): Promise<string> {
  const address = newAddress()
  await page.context().setExtraHTTPHeaders({ "x-forwarded-for": address })
  return address
}

/** Runs the accounts command line against the e2e database; returns its output. */
export function accountsCli(args: string[], extraEnv: Record<string, string> = {}): string {
  const [command, ...rest] = PYTHON
  const result = spawnSync(command!, [...rest, "-m", "priorauth.accounts", ...args], {
    cwd: DIR,
    env: { ...process.env, ...backendEnv, ...extraEnv },
    encoding: "utf-8",
  })
  if (result.status !== 0) {
    throw new Error(`accounts ${args[0]} failed (${result.status}): ${result.stderr}`)
  }
  return result.stdout
}

const LINK_RE = /https?:\/\/\S+#t=[A-Za-z0-9_-]+/

/** The link in the newest outbox email to this address (EMAIL_MODE=outbox, priorauth.email). */
export async function newestOutboxLink(to: string): Promise<string> {
  let link: string | undefined
  await expect
    .poll(
      () => {
        link = newestEmail(to)?.text.match(LINK_RE)?.[0]
        return link
      },
      { message: `an outbox email with a link to ${to}`, timeout: 10_000 }
    )
    .toBeTruthy()
  return link!
}

type OutboxEmail = { to: string; subject: string; text: string }

/** File names start with a UTC timestamp, so the last match in name order is the newest. */
export function newestEmail(to: string): OutboxEmail | undefined {
  const folder = path.join(DIR, "outbox")
  let names: string[]
  try {
    names = readdirSync(folder).filter((n) => n.endsWith(".json"))
  } catch {
    return undefined
  }
  return names
    .sort()
    .map((n) => JSON.parse(readFileSync(path.join(folder, n), "utf-8")) as OutboxEmail)
    .filter((e) => e.to === to)
    .at(-1)
}

export function outboxCount(to: string): number {
  const folder = path.join(DIR, "outbox")
  try {
    return readdirSync(folder)
      .filter((n) => n.endsWith(".json"))
      .map((n) => JSON.parse(readFileSync(path.join(folder, n), "utf-8")) as OutboxEmail)
      .filter((e) => e.to === to).length
  } catch {
    return 0
  }
}

/** Fills the sign-in form; does not wait for the outcome. */
export async function submitSignIn(page: Page, username: string, password: string) {
  await page.goto("/login")
  await page.getByLabel("Username").fill(username)
  await page.getByLabel("Password").fill(password)
  await page.getByRole("button", { name: "Sign in" }).click()
}

/** Signs in and waits for the cases dashboard. */
export async function signIn(page: Page, username: string, password: string) {
  await submitSignIn(page, username, password)
  await page.waitForURL(`${BASE_URL}/`)
  await expect(page.getByRole("heading", { name: "Cases", level: 1 })).toBeVisible()
}

/** The sign-in form's error (our alert: Next.js's route announcer is a role="alert" too). */
export const loginError = (page: Page) => page.locator("#login-error")

/** Sets a password on the /invite or /reset-password page the link opens. */
export async function choosePassword(page: Page, link: string, password: string, submit: string) {
  await page.goto(link)
  await page.getByLabel("New password").fill(password)
  await page.getByLabel("Repeat password").fill(password)
  await page.getByRole("button", { name: submit }).click()
}

/** An API client signed in as a seeded role, through the real Next.js proxy (/api/*). */
export async function apiAs(role: Role): Promise<APIRequestContext> {
  return request.newContext({
    baseURL: BASE_URL,
    storageState: authFile(role),
    extraHTTPHeaders: { "x-forwarded-for": newAddress() },
  })
}

/**
 * A new active account: the admin invites it through the API (as the invite dialog does), and
 * the person sets a password from the emailed link in a browser page of its own.
 */
export async function createAccount(
  admin: APIRequestContext,
  page: Page,
  role: Role,
  prefix: string = role
): Promise<Account> {
  const username = uniqueName(`e2e-${prefix}`)
  const email = `${username}@example.org`
  const res = await admin.post("/api/admin/users", {
    data: { username, display_name: `E2E ${prefix}`, email, role },
  })
  expect(res.status(), await res.text()).toBe(201)
  const { user } = (await res.json()) as { user: { id: string } }
  const password = newPassword()
  await takeNewAddress(page)
  await choosePassword(page, await newestOutboxLink(email), password, "Create account")
  await page.waitForURL(/\/login\?.*reason=ready/)
  return { id: user.id, username, password, email }
}
