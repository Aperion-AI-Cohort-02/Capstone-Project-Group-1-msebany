import { expect, test } from "@playwright/test"

import {
  authFile,
  choosePassword,
  newestOutboxLink,
  newPassword,
  signIn,
  uniqueName,
  takeNewAddress,
} from "./support"

/** Guide ch. 13, invite.spec.ts: invite → outbox → set a password → sign in; the link works once. */

test.use({ storageState: authFile("admin") })

test("an invited person sets a password once and signs in", async ({ page, browser }) => {
  const username = uniqueName("e2e-invitee")
  const email = `${username}@example.org`
  await takeNewAddress(page)

  await page.goto("/admin/users")
  await page.getByRole("button", { name: "Invite user" }).click()
  const dialog = page.getByRole("dialog")
  await dialog.getByLabel("Display name").fill("Invited Person")
  await dialog.getByLabel("Username").fill(username)
  await dialog.getByLabel("Email").fill(email)
  await dialog.getByLabel("Role").selectOption("reviewer")
  await dialog.getByRole("button", { name: "Send invite" }).click()
  await expect(page.getByRole("dialog")).toContainText("We emailed the")

  const link = await newestOutboxLink(email)
  const invitee = await browser.newPage() // the invited person's own browser, signed out
  await takeNewAddress(invitee)

  // A common password passes the browser's hints; the server refuses it and says why.
  await choosePassword(invitee, link, "PriorAuth-portal-2026!", "Create account")
  await expect(invitee.getByText("This password is too common.")).toBeVisible()
  expect(invitee.url()).toContain("/invite")

  const password = newPassword()
  await invitee.getByLabel("New password").fill(password)
  await invitee.getByLabel("Repeat password").fill(password)
  await invitee.getByRole("button", { name: "Create account" }).click()
  await invitee.waitForURL(/\/login\?.*reason=ready/)
  await signIn(invitee, username, password)

  // The same link again: used up.
  await invitee.goto(link)
  await expect(invitee.getByText("This invite link is not valid any more.")).toBeVisible()
  await invitee.close()
})
