import { expect, test, type Page } from "@playwright/test"
import path from "node:path"

import summary from "./fixtures/evaluation_dev.json"

import { takeOwnAddress } from "./client-address"

/**
 * Evaluation page (P-36): metric cards, rules vs rules + Gemini, route misses and the LangSmith
 * link, with GET /api/evaluation/summary mocked in the browser by the API's real answer for the
 * committed reports/ (scripts/make_e2e_evaluation_fixture.py; a backend test keeps it current).
 * Runs axe in light and dark mode at 1280 and 768 px, and follows a route miss to New case.
 *
 * Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
 * Screenshots go to SCREENSHOT_DIR when set, otherwise to the test's output folder.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const AXE = path.resolve("node_modules/axe-core/axe.min.js")
const STATUS_WORD = {
  met: "Met",
  near: "Close to target",
  not_met: "Not met",
  not_measured: "Not measured",
} as const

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
  await page.goto("/login?callbackUrl=%2Fevaluation")
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL("**/evaluation")
}

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("shows the current dev numbers, no serious axe issues", async ({ page }) => {
        await page.route("**/api/evaluation/summary", (r) => r.fulfill({ json: summary }))
        await signIn(page)

        await expect(page.getByRole("heading", { name: "Proposal metrics" })).toBeVisible()
        for (const m of summary.metrics) {
          const card = page.locator(`[data-metric="${m.key}"]`)
          await expect(card.getByRole("heading", { name: m.metric })).toBeVisible()
          await expect(card).toContainText(m.display)
          await expect(card).toContainText(`Target ${m.target}`)
          await expect(card.locator("[data-status]")).toHaveText(
            STATUS_WORD[m.status as keyof typeof STATUS_WORD]
          )
        }
        await expect(page.locator("[data-slot='chart'] .recharts-bar-rectangle")).toHaveCount(
          summary.comparison.length * 2
        )
        for (const miss of summary.route_misses) {
          await expect(
            page.getByRole("link", { name: `Open ${miss.case} in New case` })
          ).toHaveAttribute("href", `/cases/new?sample=${miss.case}`)
        }
        await expect(page.getByText(/Comparison link not configured/)).toBeVisible()

        expect(await seriousViolations(page)).toEqual([])
        await shot(page, `evaluation-${colorScheme}`)
      })
    })
  }
}

test("a route miss opens New case with that sample, creating nothing", async ({ page }) => {
  await page.route("**/api/evaluation/summary", (r) => r.fulfill({ json: summary }))
  let created = false
  await page.route("**/api/cases", (r) => {
    if (r.request().method() === "POST") created = true
    return r.fulfill({ status: 500, json: {} })
  })
  await signIn(page)
  const first = summary.route_misses[0]!.case
  await page.getByRole("link", { name: `Open ${first} in New case` }).click()
  await page.waitForURL(`**/cases/new?sample=${first}`)
  await expect(page.getByText(/Starting from sample case/)).toContainText(first)
  await expect(page.getByRole("button", { name: "Use this sample" })).toBeVisible()
  expect(created).toBe(false)
})
