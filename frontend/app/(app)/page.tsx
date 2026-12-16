import { FilePlus2Icon, InboxIcon, SearchXIcon } from "lucide-react"
import Link from "next/link"

import { EmptyState } from "@/components/features/EmptyState"
import { PageHeader } from "@/components/features/PageHeader"
import { Button } from "@/components/ui/button"

export default async function CasesPage({ searchParams }: PageProps<"/">) {
  const raw = (await searchParams).q
  const query = (Array.isArray(raw) ? raw[0] : raw)?.trim()

  const newCase = (
    <Button asChild>
      <Link href="/cases/new">
        <FilePlus2Icon aria-hidden />
        New case
      </Link>
    </Button>
  )

  return (
    <>
      <PageHeader
        title="Cases"
        description="Prior-authorization requests for lumbar spine MRI (CPT 72148), newest first."
        actions={newCase}
      />
      {/* The case list arrives with the API client (P-31); until then the list is empty. */}
      {query ? (
        <EmptyState icon={SearchXIcon} title={`No cases match “${query}”`}>
          Check the case ID (for example case_001) or search by the member&apos;s last name.
        </EmptyState>
      ) : (
        <EmptyState icon={InboxIcon} title="No cases yet" action={newCase}>
          Upload a clinic&apos;s documents, or start from one of the synthetic sample cases.
        </EmptyState>
      )}
    </>
  )
}
