import { expect, test } from "@playwright/test"

import {
  apiAs,
  choosePassword,
  createAccount,
  INVALID_LOGIN,
  loginError,
  newestOutboxLink,
  newPassword,
  outboxCount,
  SESSION_ENDED,
  signIn,
  submitSignIn,
  takeNewAddress,
} from "./support"

/**
 * Guide ch. 13, reset.spec.ts: forgot password → outbox → reset; the session still open in a
 * second browser ends; the new password signs in and the old one no longer does.
 */

test("forgot password resets it and ends the other session", async ({ page, browser }) => {
  const adminApi = await apiAs("admin")
  const oldSession = await browser.newPage() // where the person is still signed in
  const person = await createAccount(adminApi, oldSession, "reviewer", "reset")
  await adminApi.dispose()
  await takeNewAddress(oldSession)
  await signIn(oldSession, person.username, person.password)

  // A second browser, signed out: forgot password.
  await takeNewAddress(page)
  const emailsBefore = outboxCount(person.email)
  await page.goto("/login")
  await page.getByRole("link", { name: "Forgot password?" }).click()
  await page.getByLabel("Username or email").fill(person.email)
  await page.getByRole("button", { name: "Send reset link" }).click()
  await expect(page.getByText("If an account matches, we sent a link.")).toBeVisible()
  await expect.poll(() => outboxCount(person.email)).toBe(emailsBefore + 1)

  const password = newPassword()
  await choosePassword(page, await newestOutboxLink(person.email), password, "Set new password")
  await page.waitForURL(/\/login\?.*reason=changed/)

  // The old session ends at its next click.
  await oldSession.getByRole("link", { name: "Evaluation" }).click()
  await oldSession.waitForURL(/\/login\?.*reason=ended/)
  await expect(oldSession.getByText(SESSION_ENDED)).toBeVisible()
  await oldSession.close()

  await submitSignIn(page, person.username, person.password)
  await expect(loginError(page)).toHaveText(INVALID_LOGIN)
  await signIn(page, person.username, password)
})
