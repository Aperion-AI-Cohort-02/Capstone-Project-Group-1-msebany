import type { Metadata } from "next"

import { PageHeader } from "@/components/features/PageHeader"
import { CRITERIA } from "@/components/features/PolicySpine"
import { STATUS_LOOK, StatusChip, type CriterionStatus } from "@/components/features/StatusChip"

export const metadata: Metadata = { title: "Help" }

const STATUS_MEANING: Record<CriterionStatus, string> = {
  met: "A document line shows the criterion is satisfied.",
  not_met: "A document line shows it is not satisfied.",
  unknown: "The documents do not say. Usually a missing page or record.",
  exception_applies: "C4 is waived because the note documents a red flag (C5).",
  not_applicable: "C5 when the note documents no red flag.",
}

export default function HelpPage() {
  return (
    <>
      <PageHeader
        title="Help"
        description="What this tool does, what it does not do, and how to read a case."
      />
      <div className="grid gap-8 lg:grid-cols-2">
        <section aria-labelledby="scope" className="flex max-w-prose flex-col gap-3">
          <h2 id="scope" className="text-xl font-semibold">
            What it does
          </h2>
          <p>
            It reads a clinic&apos;s documents for a lumbar spine MRI request, checks them against
            policy CRHP-RAD-014, and drafts a cover letter in which every claim cites a document
            line. You review the result and approve, reject or request changes.
          </p>
          <h2 className="pt-2 text-xl font-semibold">What it does not do</h2>
          <ul className="list-disc space-y-1 pl-5">
            <li>It does not diagnose or decide medical necessity.</li>
            <li>It never sends anything to a payer. You submit an approved packet yourself.</li>
            <li>It uses synthetic data only. Do not upload real patient documents.</li>
          </ul>
        </section>

        <section aria-labelledby="statuses" className="flex flex-col gap-3">
          <h2 id="statuses" className="text-xl font-semibold">
            Criterion statuses
          </h2>
          <dl className="divide-y rounded-lg border bg-card">
            {(Object.keys(STATUS_LOOK) as CriterionStatus[]).map((status) => (
              <div key={status} className="grid gap-2 px-4 py-3 sm:grid-cols-[10rem_1fr]">
                <dt>
                  <StatusChip status={status} />
                </dt>
                <dd className="text-muted-foreground">{STATUS_MEANING[status]}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section aria-labelledby="criteria" className="flex flex-col gap-3 lg:col-span-2">
          <h2 id="criteria" className="text-xl font-semibold">
            Policy criteria
          </h2>
          <ul className="grid gap-x-8 gap-y-2 sm:grid-flow-col sm:grid-cols-2 sm:grid-rows-4">
            {CRITERIA.map((c) => (
              <li key={c.id} className="flex gap-3">
                <span className="w-7 shrink-0 font-semibold text-primary tabular-nums">{c.id}</span>
                <span>
                  {c.title}{" "}
                  <span className="text-xs text-muted-foreground tabular-nums">({c.clauses})</span>
                </span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  )
}
