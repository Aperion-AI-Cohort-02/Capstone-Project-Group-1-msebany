import { Suspense } from "react"

import { AppShell } from "@/components/features/AppShell"
import { QueryProvider } from "@/components/features/QueryProvider"
import { ShellSkeleton } from "@/components/features/ShellSkeleton"

export default function SignedInLayout({ children }: LayoutProps<"/">) {
  return (
    <QueryProvider>
      <Suspense fallback={<ShellSkeleton />}>
        <AppShell>{children}</AppShell>
      </Suspense>
    </QueryProvider>
  )
}
