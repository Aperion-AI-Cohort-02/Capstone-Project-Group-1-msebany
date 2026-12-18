// @vitest-environment node
import { readFileSync } from "node:fs"
import { fileURLToPath } from "node:url"

import { describe, expect, it } from "vitest"

import { ROLE_PERMISSIONS, ROLES, can, canCreateCases, type Role } from "./roles"

const PERMISSIONS_PY = fileURLToPath(
  new URL("../../../src/priorauth/api/permissions.py", import.meta.url)
)

/** The permission names of one frozenset block in permissions.py (VIEWER, REVIEWER, ADMIN),
 * following "X | {...}" to the set it extends. */
function pythonSet(source: string, name: string): Set<string> {
  const match = new RegExp(`^${name}: frozenset\\[str\\] = ([\\s\\S]*?)\\n(?=\\S)`, "m").exec(
    source
  )
  if (!match) throw new Error(`${name} not found in permissions.py`)
  const body = match[1] ?? ""
  const names = new Set([...body.matchAll(/"([a-z]+:[a-z]+)"/g)].map((m) => m[1] ?? ""))
  const base = /^([A-Z]+) \|/.exec(body.trim())
  if (base?.[1]) for (const p of pythonSet(source, base[1])) names.add(p)
  return names
}

describe("ROLE_PERMISSIONS", () => {
  it("matches src/priorauth/api/permissions.py", () => {
    const source = readFileSync(PERMISSIONS_PY, "utf8")
    const python: Record<Role, Set<string>> = {
      admin: pythonSet(source, "ADMIN"),
      reviewer: pythonSet(source, "REVIEWER"),
      viewer: pythonSet(source, "VIEWER"),
    }
    for (const role of ROLES) {
      expect([...ROLE_PERMISSIONS[role]].sort(), role).toEqual([...python[role]].sort())
    }
  })
})

describe("can", () => {
  it("lets a viewer read but not decide, create or manage", () => {
    expect(can("viewer", "cases:read")).toBe(true)
    expect(can("viewer", "cases:decide")).toBe(false)
    expect(can("viewer", "cases:create")).toBe(false)
    expect(can("viewer", "users:read")).toBe(false)
  })

  it("gives user management to admins only", () => {
    expect(can("admin", "users:manage")).toBe(true)
    expect(can("reviewer", "users:manage")).toBe(false)
    expect(can("admin", "cases:decide")).toBe(true)
  })

  it("gives an unknown or missing role nothing", () => {
    expect(can("superuser", "cases:read")).toBe(false)
    expect(can(undefined, "cases:read")).toBe(false)
    expect(can(null, "cases:read")).toBe(false)
    expect(canCreateCases("")).toBe(false)
  })
})
