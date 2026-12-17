/**
 * Role checks the Next.js server makes itself, for routes that never reach FastAPI
 * (/api/uploads). Mirrors src/priorauth/api/permissions.py: an unknown role may do nothing.
 * UI code may use these to hide controls, but FastAPI stays the real gate.
 */

const CASE_CREATORS: ReadonlySet<string> = new Set(["admin", "reviewer"])

/** cases:create (admin and reviewer; not viewer). */
export function canCreateCases(role: string | null | undefined): boolean {
  return !!role && CASE_CREATORS.has(role)
}
