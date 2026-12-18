import { expect, test, type Page, type Route } from "@playwright/test"
import path from "node:path"

import { takeOwnAddress } from "./client-address"

/**
 * New case screen (wireframe 2), every state, with the network mocked in the browser:
 * /api/uploads (Blob tokens), the Blob PUT, /api/cases and the run's SSE stream. Apart from the
 * sign-in itself, nothing reaches a backend or a Blob store.
 *
 * Needs a reviewer login from the environment (throwaway values, never real ones):
 *   E2E_USER, E2E_PASSWORD: an account in the database of the backend the server signs in
 *   through (frontend/README.md, "End-to-end tests").
 * Screenshots go to SCREENSHOT_DIR when set, otherwise to the test's output folder.
 */

const USER = process.env.E2E_USER ?? ""
const PASSWORD = process.env.E2E_PASSWORD ?? ""
test.skip(!USER || !PASSWORD, "Set E2E_USER and E2E_PASSWORD (see the comment above).")

const BLOB_API = "https://vercel.com/api/blob/**"
const blobUrl = (name: string) => `https://store123.private.blob.vercel-storage.com/${name}`

async function shot(page: Page, name: string) {
  const width = page.viewportSize()?.width ?? 0
  const file = `${name}-${width}.png`
  const dir = process.env.SCREENSHOT_DIR
  await page.screenshot({
    path: dir ? path.join(dir, file) : test.info().outputPath(file),
    fullPage: true,
  })
}

/** Our alert: Next.js's route announcer is a role="alert" too. */
const alertWith = (page: Page, text: string) => page.getByRole("alert").filter({ hasText: text })

/** Radix moves focus into a menu after its open animation; keys sent earlier are lost. */
async function menuSettled(page: Page) {
  await page
    .getByRole("menu")
    .evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)))
  await page.waitForTimeout(200) // about the pause between a person's key presses
}

async function signIn(page: Page) {
  await takeOwnAddress(page)
  await page.goto("/login?callbackUrl=%2Fcases%2Fnew")
  await page.getByLabel("Username").fill(USER)
  await page.getByLabel("Password").fill(PASSWORD)
  await page.getByRole("button", { name: "Sign in" }).click()
  await page.waitForURL("**/cases/new")
  await expect(page.getByRole("heading", { name: "New case" })).toBeVisible()
  // Keys pressed before hydration reach buttons that have no handlers yet; network idle is not
  // enough, so wait until React owns the form (its fiber key on the file input).
  await page.waitForFunction(() => {
    const input = document.querySelector('[data-testid="file-input"]')
    return !!input && Object.keys(input).some((k) => k.startsWith("__reactFiber"))
  })
}

type BlobBehaviour = (pathname: string, route: Route) => Promise<void> | void

/** Mocks the token route, the Blob PUT (behaviour per file), case creation and the run. */
async function mockNetwork(page: Page, blob: BlobBehaviour, caseId = "case_041") {
  await page.route("**/api/uploads", (route) =>
    route.fulfill({
      json: { type: "blob.generate-client-token", clientToken: "vercel_blob_client_store123_e2e" },
    })
  )
  await page.route(BLOB_API, async (route) => {
    const pathname = new URL(route.request().url()).searchParams.get("pathname") ?? ""
    await blob(pathname, route)
  })
  await page.route("**/api/cases", (route) =>
    route.request().method() === "POST"
      ? route.fulfill({ status: 201, json: { case_id: caseId } })
      : route.fallback()
  )
  await page.route(`**/api/cases/${caseId}/runs`, (route) =>
    route.fulfill({
      headers: { "content-type": "text/event-stream" },
      body: [
        ["run_started", { case_id: caseId, run_id: "r1", trace_url: null }],
        ["step_finished", { case_id: caseId, node: "intake_documents" }],
        ["step_finished", { case_id: caseId, node: "search_policy" }],
        ["step_finished", { case_id: caseId, node: "assess_readiness" }],
        ["awaiting_approval", { case_id: caseId }],
      ]
        .map(([e, d]) => `event: ${e}\ndata: ${JSON.stringify(d)}\n\n`)
        .join(""),
    })
  )
}

const okBlob: BlobBehaviour = (pathname, route) =>
  route.fulfill({
    json: {
      url: blobUrl(pathname),
      downloadUrl: blobUrl(pathname),
      pathname,
      contentType: "application/pdf",
      contentDisposition: "inline",
    },
  })

const file = (name: string, mimeType: string, kb: number) => ({
  name,
  mimeType,
  buffer: Buffer.alloc(kb * 1024, 1),
})
const DOCS = [
  file("referral_order.pdf", "application/pdf", 412),
  file("insurance_card.jpg", "image/jpeg", 1229),
  file("clinical_note.docx", "", 96),
  file("therapy_record.pdf", "application/pdf", 230),
]

for (const width of [1280, 768]) {
  test.describe(`New case at ${width} px`, () => {
    test.use({ viewport: { width, height: 900 } })

    test("idle, files with an invalid one, and the sample menu", async ({ page }) => {
      await signIn(page)
      await shot(page, "01-idle")

      await page
        .getByTestId("file-input")
        .setInputFiles([...DOCS.slice(0, 2), file("notes.exe", "application/x-msdownload", 1)])
      await expect(page.getByText("notes.exe is not a supported type.")).toBeVisible()
      await shot(page, "02-files-invalid")

      await page.getByRole("button", { name: "Start preparation" }).click()
      await expect(alertWith(page, "Remove the file that can't be used")).toBeVisible()
      await shot(page, "03-start-blocked")

      await page.getByRole("button", { name: "Use a sample case" }).click()
      await expect(page.getByRole("menu")).toBeVisible()
      await menuSettled(page)
      await shot(page, "04-sample-menu")
    })

    test("uploading, a per-file error, retry, then the success toast", async ({ page }) => {
      let release: () => void = () => {}
      const held = new Promise<void>((r) => (release = r))
      let failTherapy = true
      await mockNetwork(page, async (pathname, route) => {
        if (pathname.includes("insurance_card")) await held // hold one upload mid-way
        if (pathname.includes("therapy_record") && failTherapy) {
          return route.fulfill({
            status: 400,
            json: { error: { code: "bad_request", message: "nope" } },
          })
        }
        return okBlob(pathname, route)
      })
      await signIn(page)
      await page.getByTestId("file-input").setInputFiles(DOCS)
      await page.getByLabel("Request date (as of)").fill("2026-12-01")
      await page.getByRole("button", { name: "Start preparation" }).click()

      await expect(
        page.getByRole("progressbar", { name: "Uploading insurance_card.jpg" })
      ).toBeVisible()
      await expect(page.getByRole("button", { name: "Uploading…" })).toBeDisabled()
      await shot(page, "05-uploading")

      release()
      await expect(alertWith(page, "1 file did not upload")).toBeVisible()
      await expect(page.getByText("Not uploaded")).toBeVisible()
      await shot(page, "06-file-error")

      failTherapy = false
      await page.getByRole("button", { name: "Retry therapy_record.pdf" }).click()
      await expect(page.getByText("Uploaded", { exact: true })).toHaveCount(4)
      await page.getByRole("button", { name: "Start preparation" }).click()

      await page.waitForURL("**/cases/case_041")
      await expect(page.getByText("Preparation started for case_041")).toBeVisible()
      await expect(page.getByText("Read documents")).toBeVisible()
      await shot(page, "07-success-toast")
    })
  })
}

test.describe("dark mode", () => {
  test.use({ viewport: { width: 1280, height: 900 }, colorScheme: "dark" })

  test("files and an error row stay readable", async ({ page }) => {
    await signIn(page)
    await page
      .getByTestId("file-input")
      .setInputFiles([DOCS[0]!, file("insurance_card.heic", "image/heic", 900)])
    await expect(page.getByText("insurance_card.heic is not a supported type.")).toBeVisible()
    await shot(page, "08-dark-files")
  })
})

test.describe("keyboard only", () => {
  test.use({ viewport: { width: 1280, height: 900 } })

  test("add, remove, date, start: no mouse", async ({ page }) => {
    await mockNetwork(page, okBlob, "case_045")
    await signIn(page)
    const dropZone = page.getByRole("button", { name: /Drop the referral order/ })

    // Tab from the top of the page to the drop zone.
    for (
      let i = 0;
      i < 40 && !(await dropZone.evaluate((el) => el === document.activeElement));
      i++
    ) {
      await page.keyboard.press("Tab")
    }
    await expect(dropZone).toBeFocused()

    // Enter must open the picker, i.e. click the file input. Playwright's "filechooser" event is
    // unreliable for a click started by a key press, so count the click, then give the input the
    // files as the native dialog would.
    const input = page.getByTestId("file-input")
    await input.evaluate((el) => {
      el.addEventListener("click", () => {
        el.dataset.clicks = String(Number(el.dataset.clicks ?? 0) + 1)
      })
    })
    await page.keyboard.press("Enter")
    await expect(input).toHaveAttribute("data-clicks", "1")
    await input.setInputFiles([...DOCS.slice(0, 2)])
    await expect(page.getByRole("list", { name: "Documents" }).getByRole("listitem")).toHaveCount(2)

    await page.keyboard.press("Tab")
    await expect(page.getByRole("button", { name: "Remove referral_order.pdf" })).toBeFocused()
    await page.keyboard.press("Enter")
    await expect(page.getByRole("button", { name: "Remove insurance_card.jpg" })).toBeFocused()

    await page.keyboard.press("Tab")
    await expect(page.getByLabel("Request date (as of)")).toBeFocused()
    await page.keyboard.type("12012026") // the native date field, typed month-day-year (en-US)
    await expect(page.getByLabel("Request date (as of)")).toHaveValue("2026-12-01")

    // Chromium keeps focus in the date field for one more Tab after its last segment.
    const sample = page.getByRole("button", { name: "Use a sample case" })
    for (let i = 0; i < 3 && !(await sample.evaluate((el) => el === document.activeElement)); i++) {
      await page.keyboard.press("Tab")
    }
    await expect(sample).toBeFocused()
    await page.keyboard.press("Tab")
    await expect(page.getByRole("button", { name: "Start preparation" })).toBeFocused()
    await page.keyboard.press("Enter")

    await page.waitForURL("**/cases/case_045")
    await expect(page.getByText("Preparation started for case_045")).toBeVisible()
  })

  test("sample case from the menu with the arrow keys", async ({ page }) => {
    await mockNetwork(page, okBlob, "case_046")
    await signIn(page)
    await page.getByRole("button", { name: "Use a sample case" }).focus()
    await page.keyboard.press("Enter")
    await menuSettled(page)
    await expect(page.getByRole("menuitem").first()).toBeFocused()
    const items = page.getByRole("menuitem")
    await page.keyboard.press("ArrowDown")
    await expect(items.nth(1)).toBeFocused()
    await page.keyboard.press("ArrowDown")
    await expect(items.nth(2)).toBeFocused()
    const request = page.waitForRequest("**/api/cases")
    await page.keyboard.press("Enter")
    expect((await request).postDataJSON()).toEqual({ sample_case: "case_008", as_of: null })
    await page.waitForURL("**/cases/case_046")
  })
})
