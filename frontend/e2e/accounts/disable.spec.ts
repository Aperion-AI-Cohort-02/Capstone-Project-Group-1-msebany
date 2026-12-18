import { expect, test } from "@playwright/test"

import {
  apiAs,
  authFile,
  createAccount,
  INVALID_LOGIN,
  loginError,
  SESSION_ENDED,
  signIn,
  submitSignIn,
  takeNewAddress,
} from "./support"

/**
 * Guide ch. 13, disable.spec.ts: two browser contexts. The reviewer is on a case page; the admin
 * disables them; the reviewer's next click ends the session and sign-in fails with the generic
 * message. Enabled again, sign-in works.
 */

test.use({ storageState: authFile("admin") })

test("a disabled reviewer is signed out at the next click", async ({ page, browser }) => {
  const adminApi = await apiAs("admin")
  const reviewerPage = await browser.newPage() // the reviewer's own browser
  const reviewer = await createAccount(adminApi, reviewerPage, "reviewer", "disable")
  await adminApi.dispose()

  await takeNewAddress(reviewerPage)
  await signIn(reviewerPage, reviewer.username, reviewer.password)
  const created = await reviewerPage.request.post("/api/cases", {
    data: { sample_case: "case_001", as_of: "2026-12-01" },
  })
  expect(created.status(), await created.text()).toBe(201)
  const { case_id: caseId } = (await created.json()) as { case_id: string }
  await reviewerPage.goto(`/cases/${caseId}`)
  await expect(reviewerPage.getByRole("heading", { name: caseId })).toBeVisible()

  // The admin disables the reviewer on the user page.
  await takeNewAddress(page)
  await page.goto(`/admin/users/${reviewer.id}`)
  await page.getByRole("button", { name: "Disable", exact: true }).click()
  await page.getByRole("dialog").getByRole("button", { name: "Disable account" }).click()
  await expect(page.getByText("Account disabled")).toBeVisible()

  // The reviewer's next click reaches the API, which refuses the old session.
  await reviewerPage.getByRole("link", { name: "Evaluation" }).click()
  await reviewerPage.waitForURL(/\/login\?.*reason=ended/)
  await expect(reviewerPage.getByText(SESSION_ENDED)).toBeVisible()
  await submitSignIn(reviewerPage, reviewer.username, reviewer.password)
  await expect(loginError(reviewerPage)).toHaveText(INVALID_LOGIN)

  // Enabled again: the same password works.
  await page.getByRole("button", { name: "Enable", exact: true }).click()
  await page.getByRole("dialog").getByRole("button", { name: "Enable account" }).click()
  await expect(page.getByText("Account enabled")).toBeVisible()
  await signIn(reviewerPage, reviewer.username, reviewer.password)
  await reviewerPage.close()
})
