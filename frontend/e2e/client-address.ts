import type { Page } from "@playwright/test"
import { randomInt } from "node:crypto"

/**
 * Gives this test's browser an address of its own (x-forwarded-for, which the Next.js server
 * passes to FastAPI as X-Client-IP). Sign-in always asks the backend since ACC-17, and the
 * backend allows 10 sign-ins a minute per address: without this, a parallel run from one
 * machine gets 429 and the sign-in waits time out. Same idea as e2e/accounts/support.ts.
 */
export async function takeOwnAddress(page: Page): Promise<void> {
  const address = `10.${randomInt(256)}.${randomInt(256)}.${randomInt(1, 255)}`
  await page.context().setExtraHTTPHeaders({ "x-forwarded-for": address })
}
