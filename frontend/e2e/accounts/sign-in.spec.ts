import { expect, test } from "@playwright/test"

import {
  apiAs,
  createAccount,
  INVALID_LOGIN,
  loginError,
  newPassword,
  seededAccounts,
  signIn,
  submitSignIn,
  takeNewAddress,
} from "./support"

/** Guide ch. 13, sign-in.spec.ts: right and wrong passwords, lockout after 10, sign out. */

test("right password opens the dashboard, and sign out ends the session", async ({ page }) => {
  const { reviewer } = seededAccounts()
  await takeNewAddress(page)
  await signIn(page, reviewer.username, reviewer.password)
  // Let the dashboard's own requests finish first: a request still in flight during sign-out
  // can put the session cookie back (the proxy renews it on every request). Found by this
  // spec; reported for ACC-16, not fixed here.
  await page.waitForLoadState("networkidle")

  await page.getByRole("button", { name: /^Account:/ }).click()
  await page.getByRole("menuitem", { name: "Sign out" }).click()
  await page.waitForURL(/\/login/)
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible()
  expect((await page.context().cookies()).map((c) => c.name)).not.toContain("authjs.session-token")
  await page.goto("/")
  await expect(page).toHaveURL(/\/login\?callbackUrl=/) // every page asks for a sign-in again
})

test("a wrong password and an unknown user get the same message", async ({ page }) => {
  const { reviewer } = seededAccounts()
  await takeNewAddress(page)

  await submitSignIn(page, reviewer.username, newPassword())
  await expect(loginError(page)).toHaveText(INVALID_LOGIN)

  await submitSignIn(page, "nobody-by-this-name", newPassword())
  await expect(loginError(page)).toHaveText(INVALID_LOGIN)
})

test("10 wrong passwords lock the account until an admin unlocks it", async ({ page, browser }) => {
  const admin = await apiAs("admin")
  const setup = await browser.newPage()
  const person = await createAccount(admin, setup, "reviewer", "lockout")
  await setup.close()

  // Each attempt from another address: the lock is per account, the rate limit per address.
  for (let attempt = 1; attempt <= 10; attempt++) {
    await takeNewAddress(page)
    await submitSignIn(page, person.username, newPassword())
    await expect(loginError(page), `attempt ${attempt}`).toHaveText(INVALID_LOGIN)
  }

  // Locked: the right password gets the very same answer.
  await takeNewAddress(page)
  await submitSignIn(page, person.username, person.password)
  await expect(loginError(page)).toHaveText(INVALID_LOGIN)

  const unlocked = await admin.post(`/api/admin/users/${person.id}/unlock`)
  expect(unlocked.status(), await unlocked.text()).toBe(200)
  await admin.dispose()

  await takeNewAddress(page)
  await signIn(page, person.username, person.password)
})
