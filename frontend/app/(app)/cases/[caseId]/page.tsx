import type { Metadata } from "next"
import { Suspense } from "react"

import { CaseRunProgress } from "@/components/features/CaseRunProgress"
import { Skeleton } from "@/components/ui/skeleton"

export const metadata: Metadata = { title: "Case" }

// Placeholder case page: starts the run (?start=1, from the New case screen) and lists its
// steps. Wireframes 3 and 4 (processing and review, P-33) replace it.
export default function CasePage({ params }: PageProps<"/cases/[caseId]">) {
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col">
      <Suspense fallback={<CaseFallback />}>
        <CaseRun params={params} />
      </Suspense>
    </div>
  )
}

async function CaseRun({ params }: { params: Promise<{ caseId: string }> }) {
  const { caseId } = await params
  return <CaseRunProgress caseId={decodeURIComponent(caseId)} />
}

function CaseFallback() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading case">
      <Skeleton className="h-8 w-48" />
      <Skeleton className="h-4 w-72" />
      <Skeleton className="h-40 w-full" />
    </div>
  )
}
