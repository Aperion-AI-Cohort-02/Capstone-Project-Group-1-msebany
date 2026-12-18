import { expect, test, type Page } from "@playwright/test"

import { apiAs, authFile, takeNewAddress } from "./support"

/**
 * Guide ch. 13, roles.spec.ts: a viewer sees no New case or decision controls, and the API
 * refuses a viewer's approval (and chat and feedback, which have no screen yet) with 403 even
 * when called straight from the page. A reviewer opening /admin/users gets "No access".
 */

test.setTimeout(180_000)

/** A case run to the approval gate by the seeded reviewer, through the API. */
async function caseAwaitingApproval(): Promise<string> {
  const reviewer = await apiAs("reviewer")
  const created = await reviewer.post("/api/cases", {
    data: { sample_case: "case_001", as_of: "2026-12-01" },
  })
  expect(created.status(), await created.text()).toBe(201)
  const { case_id: caseId } = (await created.json()) as { case_id: string }
  // The run's Server-Sent Events end when the graph pauses at the approval gate.
  const run = await reviewer.post(`/api/cases/${caseId}/runs`, { timeout: 150_000 })
  expect(run.status()).toBe(200)
  expect(await run.text()).toContain("event: awaiting_approval")
  await reviewer.dispose()
  return caseId
}

/** POST from the signed-in page itself, as a curious viewer could in the dev tools. */
function postFromPage(page: Page, path: string, body: unknown): Promise<number> {
  return page.evaluate(
    async ([url, json]) =>
      (
        await fetch(url, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(json),
        })
      ).status,
    [path, body] as const
  )
}

test.describe("viewer", () => {
  test.use({ storageState: authFile("viewer") })

  test("reads cases but has no controls, and the API refuses", async ({ page }) => {
    const caseId = await caseAwaitingApproval()
    await takeNewAddress(page)

    await page.goto("/")
    await expect(page.getByRole("heading", { name: "Cases", level: 1 })).toBeVisible()
    await expect(page.getByRole("link", { name: caseId })).toBeVisible()
    await expect(page.getByRole("link", { name: "New case" })).toHaveCount(0)

    await page.goto(`/cases/${caseId}`)
    await expect(
      page.getByText("Waiting for a reviewer. Your role can read this case but cannot approve")
    ).toBeVisible()
    for (const name of [/approve/i, /reject/i, /request changes/i, /chat|ask/i, /feedback/i]) {
      await expect(page.getByRole("button", { name })).toHaveCount(0)
    }

    expect(
      await postFromPage(page, `/api/cases/${caseId}/approval`, { decision: "approved" })
    ).toBe(403)
    expect(await postFromPage(page, `/api/cases/${caseId}/chat`, { question: "Why?" })).toBe(403)
    expect(await postFromPage(page, `/api/cases/${caseId}/feedback`, { score: 1 })).toBe(403)
    expect(await postFromPage(page, "/api/cases", { sample_case: "case_001", as_of: null })).toBe(
      403
    )
  })
})

test.describe("reviewer", () => {
  test.use({ storageState: authFile("reviewer") })

  test("has no access to the admin pages", async ({ page }) => {
    await takeNewAddress(page)
    await page.goto("/admin/users")
    await expect(page.getByRole("heading", { name: "No access", level: 1 })).toBeVisible()
    await expect(page.getByRole("link", { name: "Users" })).toHaveCount(0)
    const res = await page.request.get("/api/admin/users")
    expect(res.status()).toBe(403)
  })
})
