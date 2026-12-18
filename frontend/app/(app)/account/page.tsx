import type { Metadata } from "next"

import { AccountView } from "@/components/features/AccountView"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "My account" }

/** My account (Reviewer Accounts Guide ch. 10): every role, linked from the user menu. FastAPI
 * acts only on the signed-in person (account:self). */
export default function AccountPage() {
  return (
    <>
      <PageHeader
        title="My account"
        description="Change how your name is shown and your password, or sign out of every device."
      />
      <AccountView />
    </>
  )
}
