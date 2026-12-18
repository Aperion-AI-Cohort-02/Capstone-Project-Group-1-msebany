import { expect, test, type Page } from "@playwright/test"
import path from "node:path"

import type { CaseDetail } from "../lib/api/client"
import { REVIEW_CASE } from "../lib/test/review-fixtures"
import fixture from "./fixtures/case_001.json"

import { takeOwnAddress } from "./client-address"

/**
 * Evidence viewer (P-34) on case_001: every citation, clicked, highlights its line.
 *
 * The backend is mocked in the browser, but with real data: e2e/fixtures/case_001.json holds
 * the citations the real rules-only intake makes for case_001 and the numbered page lines
 * GET /cases/{id}/documents/{doc_id}/text serves (scripts/make_e2e_case001_fixture.py).
 * tests/api/test_documents.py checks the real endpoint against case_001's citations.
 *
 * Also runs axe with a line highlighted, in light and dark mode at 1280 and 768 px.
 *
 * Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
 * Screenshots go to SCREENSHOT_DIR when set, otherwise to the test's output folder.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const CASE = {
  ...REVIEW_CASE,
  case_id: fixture.case_id,
  documents: fixture.documents,
  readiness: fixture.readiness,
  packet: { ...REVIEW_CASE.packet!, route: fixture.readiness.route },
} as CaseDetail
const PAGES = fixture.pages as Record<string, Record<string, unknown>>
const REFS = CASE.readiness!.criteria.flatMap((c) => c.evidence ?? [])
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

const squash = (text: string) => text.split(/\s+/).filter(Boolean).join(" ")

async function openReview(page: Page) {
  const textRequests: string[] = []
  await page.route(`**/api/cases/${CASE.case_id}`, (route) => route.fulfill({ json: CASE }))
  await page.route(`**/api/cases/${CASE.case_id}/documents/*/text*`, (route) => {
    const url = new URL(route.request().url())
    textRequests.push(url.pathname + url.search)
    const docId = url.pathname.split("/").at(-2)!
    const body = PAGES[docId]?.[url.searchParams.get("page") ?? "none"]
    return body
      ? route.fulfill({ json: body })
      : route.fulfill({
          status: 404,
          json: { error: { code: "page_out_of_range", message: "No such page." } },
        })
  })
  await takeOwnAddress(page)
  await page.goto(`/login?callbackUrl=%2Fcases%2F${CASE.case_id}`)
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL(`**/cases/${CASE.case_id}`)
  await expect(page.getByRole("heading", { name: "Return risk" })).toBeVisible()
  return textRequests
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

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("each case_001 citation highlights its line in view", async ({ page }) => {
        const textRequests = await openReview(page)
        const buttons = page
          .getByRole("list", { name: "Criteria C1 to C7" })
          .getByRole("button", { name: /^Show source / })
        await expect(buttons).toHaveCount(REFS.length)
        expect(REFS.length).toBeGreaterThanOrEqual(30)

        for (const [i, ref] of REFS.entries()) {
          const doc = CASE.documents.find((d) => d.name === ref.file)!
          await buttons.nth(i).click()
          await expect(buttons.nth(i)).toHaveAttribute("aria-pressed", "true")

          const where = ref.page != null ? `, page ${ref.page}` : ""
          const text = page.getByRole("region", { name: `Text of ${doc.original_name}${where}` })
          const cited = text.locator('[aria-current="true"]')
          await expect(cited, `citation ${i}: ${doc.original_name} L${ref.line}`).toHaveCount(1)
          await expect(cited).toHaveAttribute("data-line", String(ref.line))
          if (ref.quote) await expect(cited).toContainText(squash(ref.quote))
          await expect(cited).toBeInViewport()

          const original = page.getByRole("link", { name: /^Open original / })
          if (doc.content_type === "application/pdf") {
            await expect(original).toHaveAttribute(
              "href",
              `/api/cases/${CASE.case_id}/documents/${doc.id}`
            )
          } else {
            await expect(original).toHaveCount(0)
          }
        }
        // Each page is fetched once, then served from the query cache.
        expect(new Set(textRequests).size).toBe(textRequests.length)

        expect(await seriousViolations(page)).toEqual([]) // in the browser: contrast too
        const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scrollWidth).toBeLessThanOrEqual(width)
        await shot(page, `evidence-${colorScheme}`)
      })
    })
  }
}
