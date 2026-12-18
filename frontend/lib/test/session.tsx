import type { ReactNode } from "react"

import { SessionRoleProvider } from "@/components/features/SessionRoleProvider"
import type { Role } from "@/lib/auth/roles"

/** A Testing Library wrapper that signs in as `${role}1` with that role (as AppShell does). */
export function asRole(role: Role, id = `${role}-id`) {
  return function SignedIn({ children }: { children: ReactNode }) {
    return (
      <SessionRoleProvider person={{ id, username: `${role}1`, role }}>
        {children}
      </SessionRoleProvider>
    )
  }
}

export const AsReviewer = asRole("reviewer")
