import type { Metadata } from "next"

import { NewCaseForm } from "@/components/features/NewCaseForm"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "New case" }

export default function NewCasePage() {
  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col">
      <PageHeader
        title="New case"
        description="Add the documents for one lumbar spine MRI request. They are checked here and again on the server before anything is read."
      />
      <NewCaseForm />
    </div>
  )
}
