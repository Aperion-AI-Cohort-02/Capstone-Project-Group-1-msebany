import { Suspense } from "react"

import { AppShell } from "@/components/features/AppShell"
import { ShellSkeleton } from "@/components/features/ShellSkeleton"

export default function SignedInLayout({ children }: LayoutProps<"/">) {
  return (
    <Suspense fallback={<ShellSkeleton />}>
      <AppShell>{children}</AppShell>
    </Suspense>
  )
}
