import type { Metadata } from "next"

import { AuthLayout } from "@/components/features/AuthLayout"
import { InviteForm } from "@/components/features/InviteForm"

// Public (proxy.ts lets it through) and sent with Referrer-Policy: no-referrer (next.config.ts).
// The invite token is in the link's fragment, which only the browser sees: InviteForm reads it.
export const metadata: Metadata = {
  title: "Set up your account",
  robots: { index: false, follow: false },
}

export default function InvitePage() {
  return (
    <AuthLayout
      title="Set up your account"
      description="Choose the password you will sign in with. Only you will know it."
    >
      <InviteForm />
    </AuthLayout>
  )
}
