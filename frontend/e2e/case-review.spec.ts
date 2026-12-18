import { expect, test, type Page } from "@playwright/test"
import path from "node:path"

import { REVIEW_CASE } from "../lib/test/review-fixtures"

import { takeOwnAddress } from "./client-address"

/**
 * Case review (wireframe 4): criteria checklist, missing documents and risk card, with
 * GET /api/cases/case_026 mocked in the browser (synthetic data, no backend). Runs axe in
 * Chromium, where color contrast can be measured, in light and dark mode at 1280 and 768 px.
 *
 * Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
 * Screenshots go to SCREENSHOT_DIR when set, otherwise to the test's output folder.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const AXE = path.resolve("node_modules/axe-core/axe.min.js")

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

async function openReview(page: Page) {
  await page.route("**/api/cases/case_026", (route) => route.fulfill({ json: REVIEW_CASE }))
  await takeOwnAddress(page)
  await page.goto("/login?callbackUrl=%2Fcases%2Fcase_026")
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL("**/cases/case_026")
  await expect(page.getByRole("heading", { name: "Return risk" })).toBeVisible()
}

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("criteria, missing documents and risk, with no serious axe issues", async ({ page }) => {
        await openReview(page)

        const criteria = page.getByRole("list", { name: "Criteria C1 to C7" })
        await expect(criteria.getByRole("heading", { level: 3 })).toHaveCount(7)
        for (const label of ["Met", "Exception applies", "Unknown"]) {
          await expect(criteria.getByText(label, { exact: true }).first()).toBeVisible()
        }
        await expect(page.getByText("Missing documents:")).toBeVisible()
        await expect(page.getByText("C6 unknown")).toBeVisible()

        const cite = page.getByRole("button", { name: "Show source order.pdf p1 L7" })
        await cite.focus()
        await page.keyboard.press("Enter")
        await expect(cite).toHaveAttribute("aria-pressed", "true")
        await expect(page.getByText(/M51\.16 Intervertebral disc disorder/)).toBeVisible()

        expect(await seriousViolations(page)).toEqual([])
        const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scrollWidth).toBeLessThanOrEqual(width)
        await shot(page, `review-${colorScheme}`)
      })
    })
  }
}
