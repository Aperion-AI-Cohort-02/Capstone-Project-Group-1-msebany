import { defineConfig, devices } from "@playwright/test"
import { randomBytes } from "node:crypto"
import { cpSync, mkdtempSync } from "node:fs"
import os from "node:os"
import path from "node:path"

/**
 * Account end-to-end tests (npm run test:e2e:accounts, guide ch. 13, ACC-15): real Next.js with
 * AUTH_SOURCE=backend, real FastAPI, a fresh SQLite database and EMAIL_MODE=outbox. Nothing is
 * mocked. A separate config from playwright.config.ts because that one's mocked specs sign in
 * with DEMO_USERS, and one Next.js server cannot do both.
 *
 * Every run gets a new temp folder (E2E_ACCOUNTS_DIR): the database, the outbox, local case
 * storage and the signed-in states. uvicorn runs inside it, because local storage paths are
 * relative to the working directory. All secrets are random per run. Ports 3100 and 8180, not the
 * dev servers' 3000 and 8080, so a dev server with other secrets is never reused by mistake.
 *
 * Needs a production build (npm run build) and the backend venv (uv sync with the dev, data, ml,
 * agents and server extras). The workers load this file again: the env guard keeps one folder.
 */

const REPO = path.resolve(__dirname, "..")
const WEB_PORT = 3100
const API_PORT = 8180

if (!process.env.E2E_ACCOUNTS_DIR) {
  const dir = mkdtempSync(path.join(os.tmpdir(), "priorauth-e2e-accounts-"))
  // The sample case the specs run, at the path local storage reads samples from.
  cpSync(
    path.join(REPO, "data", "cases", "case_001", "documents"),
    path.join(dir, "data", "cases", "case_001", "documents"),
    { recursive: true }
  )
  process.env.E2E_ACCOUNTS_DIR = dir
  process.env.E2E_API_KEY = `e2e-${randomBytes(24).toString("hex")}`
  process.env.E2E_AUTH_SECRET = randomBytes(32).toString("base64url")
}
const DIR = process.env.E2E_ACCOUNTS_DIR
const sqliteUrl = `sqlite:///${path.join(DIR, "e2e.sqlite").replaceAll("\\", "/")}`

/** The backend's settings; the seed step's CLI uses the same (e2e/accounts/support.ts). */
export const backendEnv: Record<string, string> = {
  PYTHONPATH: path.join(REPO, "src"), // this checkout, also when the venv was installed from another
  DATABASE_URL: sqliteUrl,
  PRIORAUTH_CHECKPOINTER: "sqlite",
  PRIORAUTH_STORAGE: "local",
  PRIORAUTH_CACHE_DIR: DIR,
  PRIORAUTH_ENV: "local",
  PRIORAUTH_OFFLINE: "1",
  LANGSMITH_TRACING: "false",
  EMAIL_MODE: "outbox",
  PWNED_PASSWORDS: "off",
  AUTH_SOURCE: "backend",
  APP_BASE_URL: `http://localhost:${WEB_PORT}`,
  ALLOWED_ORIGINS: `http://localhost:${WEB_PORT}`,
  BACKEND_API_KEY: process.env.E2E_API_KEY!,
}

/** uv runs the project's venv (UV_PROJECT_ENVIRONMENT locally, .venv in CI), never syncing it. */
export const PYTHON = ["uv", "run", "--no-sync", "--project", REPO, "python"]

export default defineConfig({
  testDir: "./e2e/accounts",
  // One database for every spec: run them one at a time.
  fullyParallel: false,
  workers: 1,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  timeout: 60_000,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    trace: "retain-on-failure",
  },
  projects: [
    { name: "setup", testMatch: /seed\.setup\.ts/ },
    {
      name: "accounts",
      testMatch: /.*\.spec\.ts/,
      dependencies: ["setup"],
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  webServer: [
    {
      command: [...PYTHON, "-m", "uvicorn", "priorauth.api.main:app", "--port", String(API_PORT)]
        .map((part) => (part.includes(" ") ? `"${part}"` : part))
        .join(" "),
      cwd: DIR,
      env: backendEnv,
      url: `http://127.0.0.1:${API_PORT}/health`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npm run start -- -p ${WEB_PORT}`,
      env: {
        AUTH_SOURCE: "backend",
        AUTH_SECRET: process.env.E2E_AUTH_SECRET!,
        BACKEND_URL: `http://127.0.0.1:${API_PORT}`,
        BACKEND_API_KEY: process.env.E2E_API_KEY!,
        DEMO_USERS: "",
        NEXT_TELEMETRY_DISABLED: "1",
      },
      url: `http://localhost:${WEB_PORT}/login`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
