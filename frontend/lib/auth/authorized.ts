/**
 * The page and API gate run by proxy.ts (Auth.js "authorized" callback).
 * - No session: API calls get a 401 JSON error (the client shows it); pages go to /login.
 * - /admin pages need role admin; anyone else goes to /forbidden. This is an early refusal
 *   only: FastAPI checks the role (from the database) on every admin call again.
 */

export const FORBIDDEN_PATH = "/forbidden"

export function isAdminPage(pathname: string): boolean {
  return pathname === "/admin" || pathname.startsWith("/admin/")
}

export function authorizedResponse(
  user: { role?: string } | null | undefined,
  url: URL
): boolean | Response {
  if (user) {
    if (isAdminPage(url.pathname) && user.role !== "admin") {
      return Response.redirect(new URL(FORBIDDEN_PATH, url))
    }
    return true
  }
  if (url.pathname.startsWith("/api/")) {
    return Response.json(
      { error: { code: "not_signed_in", message: "Please sign in again." } },
      { status: 401 }
    )
  }
  return false
}
