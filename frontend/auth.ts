import NextAuth, { type NextAuthConfig } from "next-auth"
import Credentials from "next-auth/providers/credentials"

import { verifyDemoUser } from "@/lib/auth/demo-users"
import { loginSchema } from "@/lib/auth/login-schema"

/**
 * Auth.js v5: demo reviewers from DEMO_USERS (lib/auth/demo-users.ts), JWT sessions in an
 * encrypted cookie (AUTH_SECRET). The reviewer name later goes to the backend as X-Reviewer
 * (P-31 proxy); the browser never sees BACKEND_API_KEY.
 */
export const authConfig = {
  pages: { signIn: "/login" },
  session: { strategy: "jwt", maxAge: 8 * 60 * 60 },
  trustHost: true,
  providers: [
    Credentials({
      credentials: {
        username: { label: "Username" },
        password: { label: "Password", type: "password" },
      },
      authorize: async (credentials) => {
        const parsed = loginSchema.safeParse(credentials)
        if (!parsed.success) return null
        return verifyDemoUser(parsed.data.username, parsed.data.password)
      },
    }),
  ],
  callbacks: {
    // Used by proxy.ts: every page but /login needs a session.
    authorized: ({ auth }) => !!auth?.user,
  },
} satisfies NextAuthConfig

export const { handlers, auth, signIn, signOut } = NextAuth(authConfig)
