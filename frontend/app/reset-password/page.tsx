import type { Metadata } from "next"

import { AuthLayout } from "@/components/features/AuthLayout"
import { ResetPasswordForm } from "@/components/features/ResetPasswordForm"

// Public (proxy.ts lets it through) and sent with Referrer-Policy: no-referrer (next.config.ts).
// The reset token is in the link's fragment, which only the browser sees: the form reads it.
export const metadata: Metadata = {
  title: "Choose a new password",
  robots: { index: false, follow: false },
}

export default function ResetPasswordPage() {
  return (
    <AuthLayout title="Choose a new password" description="Only you will know it.">
      <ResetPasswordForm />
    </AuthLayout>
  )
}
