import { defineConfig, devices } from "@playwright/test"

// End-to-end tests (npm run test:e2e). Browsers: npx playwright install chromium.
export default defineConfig({
  testDir: "./e2e",
  // The account specs need the real backend: playwright.accounts.config.ts (npm run test:e2e:accounts).
  testIgnore: "accounts/**",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: "list",
  use: {
    baseURL: "http://localhost:3000",
    trace: "on-first-retry",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: "npm run start",
    url: "http://localhost:3000/login",
    reuseExistingServer: !process.env.CI,
  },
})
