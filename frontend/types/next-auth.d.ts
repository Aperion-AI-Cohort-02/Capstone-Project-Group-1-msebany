import type { DefaultSession } from "next-auth"

// Fields this app adds to the Auth.js user, session and token (lib/auth/session-token.ts).

declare module "next-auth" {
  interface User {
    displayName?: string
    role?: string
    sessionVersion?: number
  }

  interface Session {
    user: {
      id?: string
      displayName?: string
      role: string
      sessionVersion?: number
    } & DefaultSession["user"]
  }
}

declare module "next-auth/jwt" {
  interface JWT {
    displayName?: string
    role?: string
    sv?: number
    checkedAt?: number
    authTime?: number
  }
}
