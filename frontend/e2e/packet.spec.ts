import { expect, test, type Page } from "@playwright/test"
import path from "node:path"

import type { CaseDetail } from "../lib/api/client"
import { REVIEW_CASE } from "../lib/test/review-fixtures"
import packet from "./fixtures/packet_case_001.json"

import { takeOwnAddress } from "./client-address"

/**
 * Packet page (wireframe 5): letter preview with footnotes, disclaimer and the PDF download,
 * with GET /api/cases/case_001 and .../packet mocked in the browser. The packet is real
 * drafter output (scripts/make_e2e_packet_fixture.py). Runs axe in light and dark mode at
 * 1280 and 768 px, and checks the 404 (not approved) state.
 *
 * Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
 * Screenshots go to SCREENSHOT_DIR when set, otherwise to the test's output folder.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const AXE = path.resolve("node_modules/axe-core/axe.min.js")
const DETAIL: CaseDetail = {
  ...REVIEW_CASE,
  case_id: "case_001",
  documents: [],
  status: "approved",
  waiting_for_approval: false,
  packet_saved: true,
  approval: { decision: "approved", reviewer: "e2e-reviewer", decided_at: "2026-12-15T14:02:00" },
}

type AxeResult = {
  violations: { id: string; impact: string | null; nodes: { target: string[] }[] }[]
}

async function seriousViolations(page: Page): Promise<string[]> {
  await page.addScriptTag({ path: AXE })
  const result = await page.evaluate(
    () =>
      (window as unknown as { axe: { run: (o: object) => Promise<AxeResult> } }).axe.run({
        runOnly: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "best-practice"],
      }) as Promise<AxeResult>
  )
  return result.violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .flatMap((v) => v.nodes.map((n) => `${v.id}: ${n.target.join(" ")}`))
}

async function shot(page: Page, name: string) {
  const width = page.viewportSize()?.width ?? 0
  const file = `${name}-${width}.png`
  const dir = process.env.SCREENSHOT_DIR
  await page.screenshot({
    path: dir ? path.join(dir, file) : test.info().outputPath(file),
    fullPage: true,
  })
}

async function signIn(page: Page) {
  await takeOwnAddress(page)
  await page.goto("/login?callbackUrl=%2Fcases%2Fcase_001%2Fpacket")
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL("**/cases/case_001/packet")
}

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("letter with footnotes, disclaimer and download, no serious axe issues", async ({
        page,
      }) => {
        await page.route("**/api/cases/case_001", (r) => r.fulfill({ json: DETAIL }))
        await page.route("**/api/cases/case_001/packet", (r) => r.fulfill({ json: packet }))
        await signIn(page)

        const letter = page.getByRole("article", { name: "Letter preview" })
        await expect(letter).toContainText("CPT 72148")
        const claims = packet.packet.claims.length
        await expect(letter.getByRole("link", { name: /^Citation \d+$/ })).toHaveCount(claims)
        await expect(
          page.getByRole("region", { name: "Citations" }).getByRole("listitem")
        ).toHaveCount(claims)
        await expect(page.getByText(/^Administrative support only\. This packet/)).toBeVisible()
        await expect(page.getByText(/Approved by e2e-reviewer/)).toBeVisible()
        await expect(page.getByRole("link", { name: "Download PDF" })).toHaveAttribute(
          "href",
          "/api/cases/case_001/packet.pdf"
        )

        expect(await seriousViolations(page)).toEqual([])
        const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scrollWidth).toBeLessThanOrEqual(width)
        await shot(page, `packet-${colorScheme}`)
      })
    })
  }
}

test("a case without an approved packet explains what to do", async ({ page }) => {
  await page.route("**/api/cases/case_001", (r) => r.fulfill({ json: DETAIL }))
  await page.route("**/api/cases/case_001/packet", (r) =>
    r.fulfill({
      status: 404,
      json: { error: { code: "packet_not_found", message: "This case has no approved packet." } },
    })
  )
  await signIn(page)
  await expect(page.getByRole("heading", { name: "No approved packet yet" })).toBeVisible()
  await expect(page.getByRole("link", { name: "Download PDF" })).toHaveCount(0)
  expect(await seriousViolations(page)).toEqual([])
})
