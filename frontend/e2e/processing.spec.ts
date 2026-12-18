import { expect, test, type Page, type Route } from "@playwright/test"
import path from "node:path"

import { REVIEW_CASE } from "../lib/test/review-fixtures"

import { takeOwnAddress } from "./client-address"

/**
 * Processing screen (wireframe 3) for case_026 with the network mocked in the browser:
 * - mid-run (another request holds the run, so the page follows it): screenshots in light and
 *   dark mode at 1280 and 768 px, with axe;
 * - a reload of an interrupted run continues it (one POST /runs) and ends at the review;
 * - a reload while the run is still held follows it without a second POST.
 * The live stream against the real backend is checked by hand (README.md, "Processing").
 * Needs the throwaway reviewer login described in e2e/new-case.spec.ts and README.md.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const AXE = path.resolve("node_modules/axe-core/axe.min.js")
const CASE = "case_026"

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

const T0 = Date.parse("2026-12-16T10:00:00Z")
const DURATIONS: Record<string, number> = {
  coordinator: 400,
  intake_documents: 6100,
  search_policy: 1200,
  assess_readiness: 100,
}

/** CaseDetail mid-run: the saved steps (with real-looking times) and the tokens so far. */
function midRun(steps: string[], status = "running", tokens = 1912) {
  let at = T0
  return {
    ...REVIEW_CASE,
    status,
    waiting_for_approval: false,
    current_step: null,
    readiness: steps.includes("assess_readiness") ? REVIEW_CASE.readiness : null,
    packet: null,
    run_id: "run-1",
    trace_url: "https://smith.langchain.com/o/demo/projects/p/r/run-1",
    guards: { max_tokens: 50_000, tokens_used: tokens },
    steps: steps.map((step, i) => {
      at += DURATIONS[step] ?? 1000
      return { seq: i + 1, step, at: new Date(at).toISOString() }
    }),
  }
}

const status = (run_status: string, db: string, current: string | null) => ({
  case_id: CASE,
  status: db,
  run_status,
  current_step: current,
  steps: [],
})

const SO_FAR = ["coordinator", "intake_documents", "coordinator", "search_policy", "coordinator"]

const sse = (events: [string, object][]) =>
  events
    .map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify({ case_id: CASE, ...d })}\n\n`)
    .join("")

type Mock = { detail: object; status: object; posts: number; sse: string }

async function mockApi(page: Page, mock: Mock) {
  await page.route(`**/api/cases/${CASE}`, (route) => route.fulfill({ json: mock.detail }))
  await page.route(`**/api/cases/${CASE}/status`, (route) => route.fulfill({ json: mock.status }))
  await page.route(`**/api/cases/${CASE}/runs`, (route: Route) => {
    mock.posts += 1
    return route.fulfill({
      status: 200,
      headers: { "content-type": "text/event-stream" },
      body: mock.sse,
    })
  })
}

async function open(page: Page) {
  await takeOwnAddress(page)
  await page.goto(`/login?callbackUrl=%2Fcases%2F${CASE}`)
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL(`**/cases/${CASE}`)
}

for (const colorScheme of ["light", "dark"] as const) {
  for (const width of [1280, 768]) {
    test.describe(`${colorScheme} at ${width} px`, () => {
      test.use({ viewport: { width, height: 900 }, colorScheme })

      test("mid-run: steps, durations, tokens and trace, with no serious axe issues", async ({
        page,
      }) => {
        await mockApi(page, {
          detail: midRun(SO_FAR),
          status: status("running", "running", "assess_readiness"),
          posts: 0,
          sse: "",
        })
        await open(page)

        await expect(page.getByText("Read documents", { exact: true })).toBeVisible()
        await expect(page.getByText("6.1 s")).toBeVisible()
        await expect(page.getByText("Find policy clauses", { exact: true })).toBeVisible()
        await expect(page.getByText("Working…")).toBeVisible()
        await expect(page.getByText("Tokens used: 1,912 / 50,000")).toBeVisible()
        await expect(page.getByRole("link", { name: /View trace/ })).toBeVisible()
        await expect(page.getByRole("status")).toContainText("already being prepared")

        expect(await seriousViolations(page)).toEqual([])
        const scrollWidth = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scrollWidth).toBeLessThanOrEqual(width)
        await shot(page, `processing-${colorScheme}`)
      })
    })
  }
}

test.describe("reconnect at 1280 px", () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test("a reload of an interrupted run continues it once and reaches the review", async ({
    page,
  }) => {
    const mock: Mock = {
      // The server stopped after "Find policy clauses" (status error, steps left).
      detail: midRun(SO_FAR, "error"),
      status: status("running", "error", "assess_readiness"),
      posts: 0,
      sse: sse([
        ["run_started", { run_id: "run-2", trace_url: null }],
        ["step_finished", { node: "assess_readiness" }],
        ["step_finished", { node: "coordinator" }],
        ["step_finished", { node: "draft_packet" }],
        ["step_finished", { node: "coordinator" }],
        ["step_finished", { node: "qa_packet" }],
        ["awaiting_approval", {}],
      ]),
    }
    await mockApi(page, mock)
    // Once the run is at the gate, the case reads as ready for review.
    await page.route(`**/api/cases/${CASE}/runs`, async (route) => {
      mock.posts += 1
      mock.detail = REVIEW_CASE
      mock.status = status("awaiting_approval", "awaiting_approval", "await_approval")
      await route.fulfill({
        status: 200,
        headers: { "content-type": "text/event-stream" },
        body: mock.sse,
      })
    })
    await open(page)

    await expect(page.getByRole("heading", { name: "Return risk" })).toBeVisible()
    expect(mock.posts).toBe(1)
  })

  test("a reload while the run is still held follows it, without a second run", async ({
    page,
  }) => {
    const mock: Mock = {
      detail: midRun(["coordinator", "intake_documents"], "running", 900),
      status: status("running", "running", "search_policy"),
      posts: 0,
      sse: "",
    }
    await mockApi(page, mock)
    await open(page)
    await expect(page.getByText("Tokens used: 900 / 50,000")).toBeVisible()
    await shot(page, "processing-following")

    // The other request saves two more steps; the page shows them on its next poll.
    mock.detail = midRun(SO_FAR, "running", 1912)
    await page.reload()
    await expect(page.getByText("Find policy clauses", { exact: true })).toBeVisible()
    await expect(page.getByText("Tokens used: 1,912 / 50,000")).toBeVisible()

    // It reaches the gate: the page opens the review by itself.
    mock.detail = REVIEW_CASE
    mock.status = status("awaiting_approval", "awaiting_approval", "await_approval")
    await expect(page.getByRole("heading", { name: "Return risk" })).toBeVisible({
      timeout: 10_000,
    })
    expect(mock.posts).toBe(0)
  })
})
