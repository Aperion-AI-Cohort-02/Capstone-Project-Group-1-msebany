import { FileTextIcon, TriangleAlertIcon } from "lucide-react"

import { CRITERIA } from "@/components/features/PolicySpine"
import { StatusChip, type CriterionStatus } from "@/components/features/StatusChip"
import { Button } from "@/components/ui/button"
import type { components } from "@/lib/api/schema"
import {
  citationSpoken,
  citationText,
  sameRef,
  type DocumentInfo,
  type SourceRef,
} from "@/lib/review-labels"
import { cn } from "@/lib/utils"

export type CriterionResult = components["schemas"]["CriterionResult"]

/** Second cue only: the chip's icon and text carry the status. */
const SEGMENT_TONE: Record<CriterionStatus, string> = {
  met: "border-success/60",
  not_met: "border-destructive/60",
  unknown: "border-warning/70",
  exception_applies: "border-info/60",
  not_applicable: "border-border",
}

const ORDER = CRITERIA.map((c) => c.id as string)

/**
 * C1–C7 as a column of segments (the lumbar spine the request is about), each with its status
 * chip, the rules engine's rationale, conflicts for the reviewer and citations as buttons.
 * Statuses come from the deterministic rules engine; this only shows them.
 */
export function CriteriaChecklist({
  criteria,
  documents = [],
  onCite,
  activeCite,
}: {
  criteria: CriterionResult[]
  documents?: DocumentInfo[]
  onCite?: (ref: SourceRef) => void
  activeCite?: SourceRef | null
}) {
  const rows = [...criteria].sort((a, b) => ORDER.indexOf(a.criterion) - ORDER.indexOf(b.criterion))

  return (
    <section aria-labelledby="criteria-heading" className="rounded-lg border bg-card p-4 sm:p-6">
      <h2 id="criteria-heading" className="text-base font-semibold">
        Criteria <span className="font-normal text-muted-foreground">(CRHP-RAD-014)</span>
      </h2>

      {rows.length === 0 ? (
        <p className="mt-4 text-sm text-muted-foreground">
          No criteria were assessed. Start the preparation again to check them.
        </p>
      ) : (
        <ol aria-label="Criteria C1 to C7" className="relative mt-4 flex flex-col">
          <span aria-hidden className="absolute top-4 bottom-4 left-[23px] w-px bg-border" />
          {rows.map((c) => (
            <CriterionRow
              key={c.criterion}
              result={c}
              documents={documents}
              onCite={onCite}
              activeCite={activeCite}
            />
          ))}
        </ol>
      )}
    </section>
  )
}

function CriterionRow({
  result,
  documents,
  onCite,
  activeCite,
}: {
  result: CriterionResult
  documents: DocumentInfo[]
  onCite?: (ref: SourceRef) => void
  activeCite?: SourceRef | null
}) {
  const title = CRITERIA.find((c) => c.id === result.criterion)?.title ?? result.criterion
  const conflicts = result.conflicts ?? []
  const evidence = result.evidence ?? []
  const clauses = result.policy_clauses ?? []

  return (
    <li data-criterion={result.criterion} className="relative flex gap-3 py-3 sm:gap-4">
      <span
        aria-hidden
        className={cn(
          "z-10 flex h-7 w-12 shrink-0 items-center justify-center rounded-md border-2 bg-card text-xs font-semibold tabular-nums",
          SEGMENT_TONE[result.status]
        )}
      >
        {result.criterion}
      </span>

      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
          <h3 className="min-h-7 content-center font-medium">
            <span className="sr-only">{result.criterion}: </span>
            {title}
          </h3>
          <StatusChip status={result.status} />
        </div>

        <p className="max-w-prose text-sm text-muted-foreground">{result.rationale}</p>

        {conflicts.length > 0 ? (
          <ul className="flex flex-col gap-1">
            {conflicts.map((text, i) => (
              <li
                key={i}
                className="flex gap-2 rounded-md border border-warning/40 bg-warning-muted px-2 py-1.5 text-sm"
              >
                <TriangleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-warning" />
                <span>
                  <span className="font-medium">Conflict: </span>
                  {text}
                </span>
              </li>
            ))}
          </ul>
        ) : null}

        {evidence.length > 0 || clauses.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5">
            {evidence.map((ref, i) => (
              <Button
                key={`${ref.file}-${ref.page}-${ref.line}-${i}`}
                type="button"
                variant="outline"
                size="xs"
                title={citationSpoken(ref, documents)}
                aria-pressed={sameRef(ref, activeCite)}
                onClick={() => onCite?.(ref)}
                className="tabular-nums aria-pressed:border-primary aria-pressed:bg-primary/10"
              >
                <FileTextIcon aria-hidden />
                {/* The name must contain the visible text (WCAG 2.5.3), so no aria-label. */}
                <span className="sr-only">Show source</span> {citationText(ref, documents)}
              </Button>
            ))}
            {clauses.length > 0 ? (
              <span className="text-xs text-muted-foreground tabular-nums">
                <span className="sr-only">Policy clauses: </span>
                {clauses.join(", ")}
              </span>
            ) : null}
          </div>
        ) : null}
      </div>
    </li>
  )
}
