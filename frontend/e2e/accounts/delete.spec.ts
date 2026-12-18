import { expect, test } from "@playwright/test"

import { apiAs, authFile, createAccount, signIn, takeNewAddress } from "./support"

/**
 * Guide ch. 13, delete.spec.ts: a reviewer approves a sample case (the real offline graph, rules
 * intake); the admin deletes the reviewer, and Delete stays disabled until the username is typed;
 * the case keeps the approver's name with "(account closed)"; the audit log shows the deletion.
 */

test.use({ storageState: authFile("admin") })
test.setTimeout(180_000)

test("a deleted reviewer's approval stays on record", async ({ page, browser }) => {
  const adminApi = await apiAs("admin")
  const reviewerPage = await browser.newPage()
  const reviewer = await createAccount(adminApi, reviewerPage, "reviewer", "delete")
  await adminApi.dispose()

  // The reviewer runs sample case_001 to the approval gate and approves the packet.
  await takeNewAddress(reviewerPage)
  await signIn(reviewerPage, reviewer.username, reviewer.password)
  await reviewerPage.goto("/cases/new?sample=case_001")
  await reviewerPage.getByLabel("Request date (as of)").fill("2026-12-01")
  await reviewerPage.getByRole("button", { name: "Use this sample" }).click()
  await reviewerPage.waitForURL(/\/cases\/case_[0-9a-f]+(\?|$)/)
  const caseId = new URL(reviewerPage.url()).pathname.split("/").at(-1)!
  await expect(reviewerPage.getByRole("button", { name: "Approve packet" })).toBeEnabled({
    timeout: 120_000,
  })
  await reviewerPage.getByRole("button", { name: "Approve packet" }).click()
  await reviewerPage
    .getByRole("dialog", { name: `Approve the packet for ${caseId}?` })
    .getByRole("button", { name: "Approve packet" })
    .click()
  await reviewerPage.waitForURL(`**/cases/${caseId}/packet`)
  await reviewerPage.close()

  // The admin deletes the reviewer: the button waits for the typed username.
  await takeNewAddress(page)
  await page.goto(`/admin/users/${reviewer.id}`)
  await page.getByRole("button", { name: "Delete account…" }).click()
  const dialog = page.getByRole("dialog")
  const confirm = dialog.getByRole("button", { name: "Delete account" })
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel(`Type ${reviewer.username} to confirm`).fill("not-the-username")
  await expect(confirm).toBeDisabled()
  await dialog.getByLabel(`Type ${reviewer.username} to confirm`).fill(reviewer.username)
  await expect(confirm).toBeEnabled()
  await confirm.click()
  await expect(page.getByText("This account was closed")).toBeVisible()

  // The case still names the approver, marked as closed.
  await page.goto(`/cases/${caseId}`)
  await expect(page.getByText(`by ${reviewer.username} (account closed)`)).toBeVisible()

  // The audit log records the deletion.
  await page.goto("/admin/audit")
  await expect(
    page.getByRole("row").filter({ hasText: "Account deleted" }).filter({
      hasText: reviewer.username,
    })
  ).toBeVisible()
})
