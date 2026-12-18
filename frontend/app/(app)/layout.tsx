import { Suspense } from "react"

import { endSessionAction } from "@/app/(app)/actions"
import { AppShell } from "@/components/features/AppShell"
import { QueryProvider } from "@/components/features/QueryProvider"
import { ShellSkeleton } from "@/components/features/ShellSkeleton"

export default function SignedInLayout({ children }: LayoutProps<"/">) {
  return (
    <QueryProvider endSession={endSessionAction}>
      <Suspense fallback={<ShellSkeleton />}>
        <AppShell>{children}</AppShell>
      </Suspense>
    </QueryProvider>
  )
}
