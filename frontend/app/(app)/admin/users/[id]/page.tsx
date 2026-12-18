import type { Metadata } from "next"
import { Suspense } from "react"

import { AdminUserDetail, AdminUserDetailSkeleton } from "@/components/features/AdminUserDetail"

export const metadata: Metadata = { title: "User" }

/** Admin · one user (guide ch. 4): profile, role, status, actions, recent activity. */
export default function AdminUserPage({ params }: PageProps<"/admin/users/[id]">) {
  return (
    <Suspense fallback={<AdminUserDetailSkeleton />}>
      <UserScreen params={params} />
    </Suspense>
  )
}

async function UserScreen({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params
  return <AdminUserDetail userId={decodeURIComponent(id)} />
}
