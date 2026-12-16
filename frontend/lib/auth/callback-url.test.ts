import { describe, expect, it } from "vitest"

import { safeCallbackUrl } from "@/lib/auth/callback-url"

describe("safeCallbackUrl", () => {
  it("keeps a path on this site", () => {
    expect(safeCallbackUrl("/cases/new?x=1")).toBe("/cases/new?x=1")
  })

  it.each([
    null,
    undefined,
    "",
    "https://evil.example",
    "//evil.example",
    "/\\evil.example",
    "/login",
  ])("falls back to / for %s", (value) => {
    expect(safeCallbackUrl(value)).toBe("/")
  })
})
