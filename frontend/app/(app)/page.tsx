import { Suspense } from "react"

import { CasesDashboard, NewCaseButton } from "@/components/features/CasesDashboard"
import { PageHeader } from "@/components/features/PageHeader"
import { Skeleton } from "@/components/ui/skeleton"

// The dashboard (wireframe 1). Filters, sort and the top bar's search live in the URL, which
// the client component reads, so it renders inside <Suspense> (Cache Components).
export default function CasesPage() {
  return (
    <>
      <PageHeader
        title="Cases"
        description="Prior-authorization requests for lumbar spine MRI (CPT 72148)."
        actions={<NewCaseButton />}
      />
      <Suspense fallback={<DashboardFallback />}>
        <CasesDashboard />
      </Suspense>
    </>
  )
}

function DashboardFallback() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading cases">
      <Skeleton className="h-28 w-full" />
      <Skeleton className="h-8 w-80" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}
