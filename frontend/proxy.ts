export { auth as proxy } from "@/auth"

// Everything needs a session except the login page, the invite page (the link is the proof),
// Auth.js's own routes and static files.
// Unauthenticated requests are redirected to /login?callbackUrl=... (authConfig.pages).
export const config = {
  matcher: [
    "/((?!login|invite|api/auth|_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|ico)$).*)",
  ],
}
