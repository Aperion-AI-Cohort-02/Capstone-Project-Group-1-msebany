import type { Metadata } from "next"
import { Suspense } from "react"

import { AuthLayout } from "@/components/features/AuthLayout"
import { LoginForm } from "@/components/features/LoginForm"
import { Skeleton } from "@/components/ui/skeleton"

export const metadata: Metadata = { title: "Sign in" }

export default function LoginPage() {
  return (
    <AuthLayout title="Sign in" description="Use your demo reviewer account.">
      <Suspense fallback={<LoginFormSkeleton />}>
        <LoginForm />
      </Suspense>
    </AuthLayout>
  )
}

function LoginFormSkeleton() {
  return (
    <div className="flex flex-col gap-6" aria-hidden>
      <Skeleton className="h-14" />
      <Skeleton className="h-14" />
      <Skeleton className="h-10" />
    </div>
  )
}
