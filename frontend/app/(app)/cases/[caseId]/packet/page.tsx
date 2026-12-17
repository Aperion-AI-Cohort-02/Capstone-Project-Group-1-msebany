import type { Metadata } from "next"
import { Suspense } from "react"

import { PacketPreview } from "@/components/features/PacketPreview"
import { Skeleton } from "@/components/ui/skeleton"

export const metadata: Metadata = { title: "Packet" }

// Packet page (wireframe 5): the approved letter with its citations and the PDF download.
export default function PacketPage({ params }: PageProps<"/cases/[caseId]/packet">) {
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col">
      <Suspense fallback={<PacketFallback />}>
        <PacketScreen params={params} />
      </Suspense>
    </div>
  )
}

async function PacketScreen({ params }: { params: Promise<{ caseId: string }> }) {
  const { caseId } = await params
  return <PacketPreview caseId={decodeURIComponent(caseId)} />
}

function PacketFallback() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading packet">
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-80" />
      <Skeleton className="h-96 w-full" />
    </div>
  )
}
