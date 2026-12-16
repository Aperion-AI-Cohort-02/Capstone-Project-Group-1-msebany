// npm run gen:api:check — fails when lib/api/schema.d.ts is stale.
// Regenerates the types from the committed openapi.json into a temp file and compares them
// with the committed file. Plain Node, so it behaves the same on Windows and in CI.
import { execFileSync } from "node:child_process"
import { mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { fileURLToPath } from "node:url"

const root = join(dirname(fileURLToPath(import.meta.url)), "..")
const committed = join(root, "lib", "api", "schema.d.ts")
const dir = mkdtempSync(join(tmpdir(), "gen-api-"))
const fresh = join(dir, "schema.d.ts")

const normalize = (text) => text.replace(/\r\n/g, "\n")

try {
  const cli = join(root, "node_modules", "openapi-typescript", "bin", "cli.js")
  execFileSync(process.execPath, [cli, join(root, "openapi.json"), "-o", fresh], {
    stdio: ["ignore", "ignore", "inherit"],
  })
  let current
  try {
    current = readFileSync(committed, "utf8")
  } catch {
    console.error("lib/api/schema.d.ts is missing. Run: npm run gen:api")
    process.exit(1)
  }
  if (normalize(current) !== normalize(readFileSync(fresh, "utf8"))) {
    console.error(
      "lib/api/schema.d.ts is stale: it does not match openapi.json.\n" +
        "Run: npm run gen:openapi && npm run gen:api, then commit both files."
    )
    process.exit(1)
  }
  console.log("lib/api/schema.d.ts is up to date.")
} finally {
  rmSync(dir, { recursive: true, force: true })
}
