import { ShieldXIcon } from "lucide-react"
import type { Metadata } from "next"
import Link from "next/link"

import { EmptyState } from "@/components/features/EmptyState"
import { PageHeader } from "@/components/features/PageHeader"
import { Button } from "@/components/ui/button"

export const metadata: Metadata = { title: "No access" }

/** Where proxy.ts sends a signed-in person who opens a page their role does not allow
 * (/admin/* for a non-admin). It never says which role would. */
export default function ForbiddenPage() {
  return (
    <>
      <PageHeader title="No access" />
      <EmptyState
        icon={ShieldXIcon}
        title="You do not have access to this page"
        action={
          <Button asChild variant="outline">
            <Link href="/">Back to cases</Link>
          </Button>
        }
      >
        If you think you need it, ask an administrator.
      </EmptyState>
    </>
  )
}
