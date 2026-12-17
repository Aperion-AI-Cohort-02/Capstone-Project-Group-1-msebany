import type { Metadata } from "next"
import { Suspense } from "react"

import { CaseReview } from "@/components/features/CaseReview"
import { Skeleton } from "@/components/ui/skeleton"

export const metadata: Metadata = { title: "Case" }

// Case page: run progress until the criteria are checked (?start=1 from the New case screen
// starts the run), then the review (wireframe 4) with its decision: approve (then the packet
// page), request changes or reject.
export default function CasePage({ params }: PageProps<"/cases/[caseId]">) {
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col">
      <Suspense fallback={<CaseFallback />}>
        <CaseScreen params={params} />
      </Suspense>
    </div>
  )
}

async function CaseScreen({ params }: { params: Promise<{ caseId: string }> }) {
  const { caseId } = await params
  return <CaseReview caseId={decodeURIComponent(caseId)} />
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
