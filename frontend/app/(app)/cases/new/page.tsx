import { UploadIcon } from "lucide-react"
import type { Metadata } from "next"

import { EmptyState } from "@/components/features/EmptyState"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "New case" }

export default function NewCasePage() {
  return (
    <>
      <PageHeader
        title="New case"
        description="Add the referral order, insurance card, clinical note and therapy records. PDF, DOCX, PNG or JPG, up to 10 files of 10 MB each."
      />
      <EmptyState icon={UploadIcon} title="Uploading is not available yet">
        Document upload and sample cases arrive with the API connection. Until then, prepare a case
        with the command line or the review screen.
      </EmptyState>
    </>
  )
}
