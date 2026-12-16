// Deletes the Next.js build output (frontend/.next) and nothing else (npm run clean).
// Clears read-only flags first: OneDrive can leave them on build folders, and then
// `next build` fails with EPERM while removing the old output.
import { chmodSync, existsSync, lstatSync, readdirSync, rmSync } from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"

const target = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..", ".next")

function makeWritable(p) {
  const stat = lstatSync(p)
  if (stat.isSymbolicLink()) return
  chmodSync(p, stat.isDirectory() ? 0o777 : 0o666)
  if (stat.isDirectory()) for (const name of readdirSync(p)) makeWritable(path.join(p, name))
}

if (!existsSync(target)) {
  console.log("clean: nothing to delete (.next does not exist)")
} else {
  makeWritable(target)
  rmSync(target, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 })
  console.log(`clean: deleted ${target}`)
}
