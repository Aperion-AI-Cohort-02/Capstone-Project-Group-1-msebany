import type { Metadata } from "next"
import { Suspense } from "react"

import { AdminAuditSkeleton, AdminAuditView } from "@/components/features/AdminAuditView"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "Audit log" }

/** Admin · Audit log (guide ch. 9). proxy.ts sends non-admins to /forbidden first; FastAPI
 * refuses GET /admin/audit and /admin/audit.csv to them anyway (audit:read). The filters live
 * in the URL, so the view renders inside <Suspense> (Cache Components). */
export default function AdminAuditPage() {
  return (
    <>
      <PageHeader
        title="Audit log"
        description="Who did what, to whom and when: sign-ins, account changes and case decisions. Entries can’t be edited or deleted."
      />
      <Suspense fallback={<AdminAuditSkeleton />}>
        <AdminAuditView />
      </Suspense>
    </>
  )
}
