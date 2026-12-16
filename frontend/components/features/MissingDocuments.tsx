import { CircleCheckIcon, FileXIcon, TriangleAlertIcon } from "lucide-react"

import type { components } from "@/lib/api/schema"
import { DOC_TYPE_LABELS } from "@/lib/review-labels"

export type MissingDocument = components["schemas"]["MissingDocument"]

/**
 * Documents the policy requires that the case does not have, with the clause that asks for
 * them, and the number of conflicts the reviewer should look at. "None" is shown, not hidden,
 * so the reviewer knows it was checked.
 */
export function MissingDocuments({
  missing = [],
  conflictCount = 0,
}: {
  missing?: MissingDocument[]
  conflictCount?: number
}) {
  return (
    <section
      aria-labelledby="missing-heading"
      className="flex flex-col gap-3 rounded-lg border bg-card px-4 py-3 text-sm sm:px-6"
    >
      <h2 id="missing-heading" className="sr-only">
        Missing documents and conflicts
      </h2>
      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <p className="flex items-center gap-2">
          {missing.length === 0 ? (
            <CircleCheckIcon aria-hidden className="size-4 text-success" />
          ) : (
            <FileXIcon aria-hidden className="size-4 text-destructive" />
          )}
          <span className="font-medium">Missing documents:</span>
          {missing.length === 0 ? "none" : missing.length}
        </p>
        <p className="flex items-center gap-2">
          {conflictCount === 0 ? (
            <CircleCheckIcon aria-hidden className="size-4 text-success" />
          ) : (
            <TriangleAlertIcon aria-hidden className="size-4 text-warning" />
          )}
          <span className="font-medium">Conflicts:</span>
          {conflictCount === 0 ? "none" : `${conflictCount}, shown with their criteria`}
        </p>
      </div>

      {missing.length > 0 ? (
        <ul aria-label="Missing documents" className="flex flex-col gap-2">
          {missing.map((m, i) => (
            <li
              key={`${m.doc_type}-${i}`}
              className="flex gap-2 rounded-md border border-destructive/30 bg-destructive-muted px-3 py-2"
            >
              <FileXIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
              <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                <p className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="font-medium">{DOC_TYPE_LABELS[m.doc_type] ?? m.doc_type}</span>
                  <span className="text-xs text-muted-foreground tabular-nums">
                    <span className="sr-only">Policy clause </span>
                    {m.policy_clause}
                  </span>
                </p>
                <p className="text-muted-foreground">{m.reason}</p>
              </div>
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  )
}
