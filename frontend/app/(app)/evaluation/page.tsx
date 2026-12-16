import { GaugeIcon } from "lucide-react"
import type { Metadata } from "next"

import { EmptyState } from "@/components/features/EmptyState"
import { PageHeader } from "@/components/features/PageHeader"

export const metadata: Metadata = { title: "Evaluation" }

export default function EvaluationPage() {
  return (
    <>
      <PageHeader
        title="Evaluation"
        description="How well packet preparation matches the reference answers on the 15 development cases."
      />
      <EmptyState icon={GaugeIcon} title="No evaluation results to show">
        Results appear here once the dev-split evaluation has run and the API serves its report.
      </EmptyState>
    </>
  )
}
