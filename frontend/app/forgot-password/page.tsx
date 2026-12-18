import type { Metadata } from "next"

import { AuthLayout } from "@/components/features/AuthLayout"
import { ForgotPasswordForm } from "@/components/features/ForgotPasswordForm"

// Public (proxy.ts lets it through) and sent with Referrer-Policy: no-referrer (next.config.ts).
export const metadata: Metadata = {
  title: "Reset your password",
  robots: { index: false, follow: false },
}

export default function ForgotPasswordPage() {
  return (
    <AuthLayout
      title="Reset your password"
      description="Enter your username or email. If an account matches, we email you a link to choose a new password."
    >
      <ForgotPasswordForm />
    </AuthLayout>
  )
}
