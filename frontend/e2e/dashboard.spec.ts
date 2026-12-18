import { expect, test, type Page } from "@playwright/test"
import path from "node:path"

import { takeOwnAddress } from "./client-address"

/**
 * Dashboard (wireframe 1): queue counts, filters, the sortable case list with masked members,
 * and the empty and loading states, with GET /api/cases and /api/cases/kpis mocked in the
 * browser (synthetic data, no backend). Runs axe in Chromium in light and dark mode at 1280 and
 * 768 px. Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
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

const minutesAgo = (m: number) => new Date(Date.now() - m * 60_000).toISOString()

const CASES = [
  ["case_026", "awaiting_approval", "expedited", "high", 0.81, "J. D•••", 2],
  ["case_014", "awaiting_approval", "request_documents", "medium", 0.55, "R. K•••", 50],
  ["case_031", "running", null, null, null, "T. W•••", 1],
  ["case_001", "saved", "standard", "low", 0.12, "A. M•••", 60],
  ["case_007", "changes_requested", "standard", "medium", 0.41, "L. P•••", 180],
  ["case_019", "new", null, null, null, null, 300],
] as const

const ITEMS = CASES.map(([case_id, status, route, risk, risk_score, member, ago]) => ({
  case_id,
  status,
  as_of: "2026-12-01",
  route,
  risk,
  risk_score,
  member,
  updated_at: minutesAgo(ago),
}))

const KPIS = { awaiting_review: 2, missing_documents: 1, high_risk: 1, approved: 1, total: 6 }

/** Mocks the list (honouring ?risk= so filtering can be seen) and the counts. */
async function mockApi(page: Page, items: typeof ITEMS | [] = ITEMS) {
  await page.route("**/api/cases/kpis", (route) =>
    route.fulfill({ json: items.length ? KPIS : { ...KPIS, ...zero } })
  )
  await page.route(
    (url) => url.pathname === "/api/cases",
    (route) => {
      const risk = new URL(route.request().url()).searchParams.get("risk")
      const rows = risk ? items.filter((c) => c.risk === risk) : items
      return route.fulfill({ json: { items: rows, total: rows.length, page: 1, page_size: 20 } })
    }
  )
}
const zero = { awaiting_review: 0, missing_documents: 0, high_risk: 0, approved: 0, total: 0 }

async function signIn(page: Page) {
  await takeOwnAddress(page)
  await page.goto("/login?callbackUrl=%2F")
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL((u) => u.pathname === "/")
}

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("queue counts and the case list, with no serious axe issues", async ({ page }) => {
        await mockApi(page)
        await signIn(page)

        const summary = page.getByRole("region", { name: "Queue summary" })
        await expect(summary.getByRole("button", { name: /Awaiting review/ })).toContainText("2")
        const table = page.getByRole("table", { name: "Cases" })
        await expect(table.getByRole("row")).toHaveCount(ITEMS.length + 1)
        await expect(table.getByText("J. D•••")).toBeVisible()
        await expect(table.getByText("Awaiting review").first()).toBeVisible()

        expect(await seriousViolations(page)).toEqual([])
        const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scrollWidth).toBeLessThanOrEqual(width)
        await shot(page, `dashboard-${colorScheme}`)
      })
    })
  }
}

test.describe("at 1280 px", () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test("filters from a queue count and sorts from a header, kept in the URL", async ({ page }) => {
    await mockApi(page)
    await signIn(page)
    const table = page.getByRole("table", { name: "Cases" })

    await page.getByRole("button", { name: /High return risk/ }).click()
    await page.waitForURL(/risk=high/)
    await expect(table.getByRole("row")).toHaveCount(2)
    await expect(page.getByRole("button", { name: /High return risk/ })).toHaveAttribute(
      "aria-pressed",
      "true"
    )

    await page.getByRole("button", { name: /^Case/ }).click()
    await page.waitForURL(/sort=case&order=asc/)
    await expect(page.getByRole("columnheader", { name: /Case/ })).toHaveAttribute(
      "aria-sort",
      "ascending"
    )
    await page.reload()
    await expect(page.getByRole("button", { name: /High return risk/ })).toHaveAttribute(
      "aria-pressed",
      "true"
    )
  })

  test("empty state", async ({ page }) => {
    await mockApi(page, [])
    await signIn(page)
    await expect(page.getByRole("heading", { name: "No cases yet" })).toBeVisible()
    await expect(page.getByText(/Upload your first one/)).toBeVisible()
    await shot(page, "dashboard-empty")
  })

  test("loading state", async ({ page }) => {
    await page.route("**/api/cases/kpis", () => new Promise(() => {})) // never answers
    await page.route(
      (url) => url.pathname === "/api/cases",
      () => new Promise(() => {})
    )
    await signIn(page)
    await expect(page.getByRole("table", { name: "Cases" })).toHaveAttribute("aria-busy", "true")
    await shot(page, "dashboard-loading")
  })
})
