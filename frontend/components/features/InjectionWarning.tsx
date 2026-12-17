"use client"

import { ShieldAlertIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useInjectionFlags } from "@/hooks/use-cases"
import type { InjectionFlag } from "@/lib/api/client"
import type { SourceRef } from "@/lib/review-labels"

/**
 * The prompt-injection warning (wireframe 4): document lines the backend flagged as
 * instruction-like text (GET /cases/{id}/injection-flags). They were treated as data and
 * ignored; the warning tells the reviewer so, and each line opens in the evidence viewer.
 * The excerpt is untrusted document text, shown as plain text only. Renders nothing while
 * loading, when nothing was flagged, or when the check failed (the review still works).
 */
export function InjectionWarning({
  caseId,
  onCite,
}: {
  caseId: string
  onCite?: (ref: SourceRef) => void
}) {
  const query = useInjectionFlags(caseId)
  const flags = query.data?.flags ?? []
  if (flags.length === 0) return null
  return (
    <section
      aria-labelledby="injection-heading"
      className="mb-6 flex gap-3 rounded-lg border border-warning/40 bg-warning-muted px-3 py-3 text-sm"
    >
      <ShieldAlertIcon aria-hidden className="mt-0.5 size-5 shrink-0 text-warning" />
      <div className="flex min-w-0 flex-col gap-2">
        <h2 id="injection-heading" className="font-semibold">
          Instruction-like text found in {flags.length === 1 ? "a document" : "the documents"}
        </h2>
        <p>
          It was treated as document data and ignored: nothing was skipped, changed or sent. Check
          the line before you decide.
        </p>
        <ul className="flex flex-col gap-1.5">
          {flags.map((f) => (
            <FlagItem key={`${f.document_id}-${f.page}-${f.line}`} flag={f} onCite={onCite} />
          ))}
        </ul>
      </div>
    </section>
  )
}

function FlagItem({ flag, onCite }: { flag: InjectionFlag; onCite?: (ref: SourceRef) => void }) {
  const file = flag.original_name ?? flag.name
  const where = [file, flag.page != null ? `p${flag.page}` : null, `L${flag.line}`]
    .filter(Boolean)
    .join(" ")
  return (
    <li className="flex flex-col gap-1 sm:flex-row sm:items-start sm:gap-2">
      <span className="flex min-w-0 flex-col">
        <span className="font-medium">{where}</span>
        <q className="break-words text-muted-foreground italic">{flag.excerpt}</q>
      </span>
      {onCite ? (
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="shrink-0 bg-background sm:ml-auto"
          onClick={() => onCite({ file: flag.name, page: flag.page, line: flag.line })}
        >
          Show line <span className="sr-only">{where}</span>
        </Button>
      ) : null}
    </li>
  )
}
