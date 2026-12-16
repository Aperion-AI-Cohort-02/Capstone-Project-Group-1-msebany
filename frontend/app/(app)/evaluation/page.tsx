import type { Metadata } from "next"

import { EvaluationView } from "@/components/features/EvaluationView"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "Evaluation" }

export default function EvaluationPage() {
  return (
    <>
      <PageHeader
        title="Evaluation"
        description="How well packet preparation matches the reference answers on the 15 development cases."
      />
      <EvaluationView />
    </>
  )
}
