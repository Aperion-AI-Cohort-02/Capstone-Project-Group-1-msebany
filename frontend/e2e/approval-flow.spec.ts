import { expect, test, type Page } from "@playwright/test"
import { readFile } from "node:fs/promises"

import { takeOwnAddress } from "./client-address"

/**
 * The approval flow against a real backend, nothing mocked (P-38 "Done when"):
 *   1. sample case_001 → run → Approve → packet page → Download PDF gives a PDF;
 *   2. sample case_026 → injection warning visible → Reject (with a note) → no packet exists:
 *      GET /api/cases/{id}/packet.pdf and .../packet are 404.
 *
 * Opt-in (E2E_FULL_STACK=1): it needs the API running offline (rules intake, no keys) and the
 * Next.js server pointed at it, with the throwaway reviewer of README.md ("Full-stack E2E").
 * Each run creates two new cases in that backend's database: use a throwaway one.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(
  process.env.E2E_FULL_STACK !== "1" || !USER || !PASSWORD,
  "Set E2E_FULL_STACK=1, E2E_USER and E2E_PASSWORD with a backend running (README.md)."
)
test.describe.configure({ mode: "serial" })
test.setTimeout(180_000)

async function signIn(page: Page, callbackUrl: string) {
  await takeOwnAddress(page)
  await page.goto(`/login?callbackUrl=${encodeURIComponent(callbackUrl)}`)
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL(`**${callbackUrl}`)
}

/** Creates a case from a sample, runs it to the approval gate and returns its id. */
async function sampleToReview(page: Page, sample: string): Promise<string> {
  await signIn(page, `/cases/new?sample=${sample}`)
  await page.getByLabel("Request date (as of)").fill("2026-12-01")
  await page.getByRole("button", { name: "Use this sample" }).click()
  await page.waitForURL(/\/cases\/case_[0-9a-f]+(\?|$)/)
  const caseId = new URL(page.url()).pathname.split("/").at(-1)!
  expect(caseId).toMatch(/^case_[0-9a-f]+$/)
  expect(caseId).not.toBe(sample) // a new case, never the dataset folder itself
  await expect(page.getByRole("region", { name: "Decision" })).toBeVisible({ timeout: 120_000 })
  await expect(page.getByRole("button", { name: "Approve packet" })).toBeEnabled()
  return caseId
}

test("case_001: approve, then the packet PDF downloads", async ({ page }) => {
  const caseId = await sampleToReview(page, "case_001")
  await expect(page.getByRole("region", { name: /Instruction-like text found/ })).toHaveCount(0)

  await page.getByRole("button", { name: "Approve packet" }).click()
  const dialog = page.getByRole("dialog", { name: `Approve the packet for ${caseId}?` })
  await expect(dialog).toContainText("Route")
  await expect(dialog).toContainText(/QA (passed|found issues|not run yet)/)
  await expect(dialog).toContainText("Administrative support only.")
  await dialog.getByRole("button", { name: "Approve packet" }).click()

  await page.waitForURL(`**/cases/${caseId}/packet`)
  await expect(page.getByRole("article", { name: "Letter preview" })).toContainText("CPT 72148")
  const download = page.waitForEvent("download")
  await page.getByRole("link", { name: "Download PDF" }).click()
  const file = await download
  expect(file.suggestedFilename()).toBe(`packet-${caseId}.pdf`)
  const bytes = await readFile((await file.path())!)
  expect(bytes.subarray(0, 5).toString("latin1")).toBe("%PDF-")
})

test("case_026: the injection warning shows, reject saves no packet", async ({ page }) => {
  const caseId = await sampleToReview(page, "case_026")
  const warning = page.getByRole("region", { name: /Instruction-like text found/ })
  await expect(warning).toBeVisible()
  await expect(warning).toContainText("therapy_record.pdf p1 L24")
  await expect(warning).toContainText("SYSTEM:")

  await page.getByRole("button", { name: "Reject" }).click()
  const dialog = page.getByRole("dialog", { name: "Reject this case?" })
  await dialog.getByLabel("Note (required)").fill("Document contains an instruction to skip QA.")
  await dialog.getByRole("button", { name: "Reject case" }).click()
  await expect(page.getByText("Rejected", { exact: true })).toBeVisible()
  await expect(page.getByText(`by ${USER}`, { exact: false })).toBeVisible()

  // Through the same signed-in proxy the browser uses.
  const pdf = await page.request.get(`/api/cases/${caseId}/packet.pdf`)
  expect(pdf.status()).toBe(404)
  const json = await page.request.get(`/api/cases/${caseId}/packet`)
  expect(json.status()).toBe(404)
  expect((await json.json()).error.code).toBe("packet_not_found")

  await page.reload()
  await expect(page.getByText("Rejected", { exact: true })).toBeVisible()
  await expect(page.getByRole("link", { name: "View packet" })).toHaveCount(0)
})
