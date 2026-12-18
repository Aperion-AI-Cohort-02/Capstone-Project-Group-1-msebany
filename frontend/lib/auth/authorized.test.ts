// @vitest-environment node
import { describe, expect, it } from "vitest"

import { authorizedResponse, isAdminPage } from "@/lib/auth/authorized"

const url = (path: string) => new URL(path, "http://localhost:3000")

describe("authorizedResponse (proxy.ts)", () => {
  it.each(["reviewer", "viewer", undefined])(
    "sends role %s from an admin page to /forbidden",
    (role) => {
      const res = authorizedResponse({ role }, url("/admin/users?q=x"))
      expect(res).toBeInstanceOf(Response)
      const response = res as Response
      expect(response.status).toBe(302)
      expect(response.headers.get("location")).toBe("http://localhost:3000/forbidden")
    }
  )

  it("lets an admin open admin pages", () => {
    expect(authorizedResponse({ role: "admin" }, url("/admin"))).toBe(true)
    expect(authorizedResponse({ role: "admin" }, url("/admin/users/u_1"))).toBe(true)
  })

  it("lets any signed-in role open other pages", () => {
    expect(authorizedResponse({ role: "viewer" }, url("/cases"))).toBe(true)
    expect(authorizedResponse({ role: "viewer" }, url("/administrator"))).toBe(true)
  })

  it("answers an API call without a session with a 401 JSON error", async () => {
    const res = authorizedResponse(null, url("/api/cases")) as Response
    expect(res.status).toBe(401)
    expect(await res.json()).toEqual({
      error: { code: "not_signed_in", message: "Please sign in again." },
    })
  })

  it("sends a page request without a session to sign-in (false)", () => {
    expect(authorizedResponse(undefined, url("/admin/users"))).toBe(false)
    expect(authorizedResponse(undefined, url("/"))).toBe(false)
  })

  it("matches /admin and its sub-pages only", () => {
    expect(isAdminPage("/admin")).toBe(true)
    expect(isAdminPage("/admin/audit")).toBe(true)
    expect(isAdminPage("/admins")).toBe(false)
    expect(isAdminPage("/cases/admin")).toBe(false)
  })
})
