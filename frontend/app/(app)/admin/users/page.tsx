import type { Metadata } from "next"

import { AdminUsersView } from "@/components/features/AdminUsersView"
import { InviteUserDialog } from "@/components/features/InviteUserDialog"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "Users" }

/** Admin · Users (guide ch. 4). proxy.ts sends non-admins to /forbidden first; FastAPI
 * refuses every admin call from them anyway (users:read, users:manage). */
export default function AdminUsersPage() {
  return (
    <>
      <PageHeader
        title="Users"
        description="Invite people, change what they may do, and close accounts. Every change is recorded in the audit log."
        actions={<InviteUserDialog />}
      />
      <AdminUsersView />
    </>
  )
}
