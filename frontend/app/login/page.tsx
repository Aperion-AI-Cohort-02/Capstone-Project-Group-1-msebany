import { ShieldCheckIcon } from "lucide-react"
import type { Metadata } from "next"
import { Suspense } from "react"

import { AuthLayout } from "@/components/features/AuthLayout"
import { LoginForm } from "@/components/features/LoginForm"
import { Skeleton } from "@/components/ui/skeleton"

export const metadata: Metadata = { title: "Sign in" }

/** Use notice (guide ch. 11): common on healthcare systems; activity is in the audit log. */
const USE_NOTICE = "Authorized users only. Activity is recorded."

export default function LoginPage() {
  return (
    <AuthLayout title="Sign in" description="Sign in with your PriorAuth Intelligence account.">
      <Suspense fallback={<LoginFormSkeleton />}>
        <LoginForm />
      </Suspense>
      <p className="flex gap-2 border-t pt-4 text-xs text-muted-foreground">
        <ShieldCheckIcon aria-hidden className="size-4 shrink-0" />
        {USE_NOTICE}
      </p>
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
