"use client"

import { createContext, useContext, type ReactNode } from "react"

import { can, type Permission } from "@/lib/auth/roles"

/** Who is signed in, as AppShell reads it from the session (server side). */
export type SessionPerson = {
  /** Account id; undefined only for an old token that is about to be ended. */
  id?: string
  username: string
  role: string
}

const SessionPersonContext = createContext<SessionPerson | null>(null)

/** Hands the signed-in person to client components under AppShell. Used only to hide
 * controls a role cannot use: FastAPI refuses the action anyway. */
export function SessionRoleProvider({
  person,
  children,
}: {
  person: SessionPerson
  children: ReactNode
}) {
  return <SessionPersonContext.Provider value={person}>{children}</SessionPersonContext.Provider>
}

/** The signed-in person, or null outside AppShell (then every can() is false). */
export function useSessionPerson(): SessionPerson | null {
  return useContext(SessionPersonContext)
}

/** Whether the signed-in person's role has the permission (UI hint only). */
export function useCan(permission: Permission): boolean {
  return can(useSessionPerson()?.role, permission)
}
