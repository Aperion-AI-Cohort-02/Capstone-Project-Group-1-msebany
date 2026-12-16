/** Where to go after sign-in: only a path on this site (no "//host", no "https://..."),
 * so a crafted login link cannot send a reviewer to another site. */
export function safeCallbackUrl(value: string | null | undefined): string {
  if (!value || !value.startsWith("/") || value.startsWith("//") || value.startsWith("/\\")) {
    return "/"
  }
  if (value.startsWith("/login")) return "/"
  return value
}
