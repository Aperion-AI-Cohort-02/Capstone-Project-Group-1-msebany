import { StatusChip } from "@/components/features/StatusChip"

/** The seven CRHP-RAD-014 criteria every packet is checked against (data/policy). */
export const CRITERIA = [
  { id: "C1", title: "Active coverage", clauses: "C1.1–C1.3" },
  { id: "C2", title: "Complete order", clauses: "C2.1–C2.4" },
  { id: "C3", title: "Qualifying diagnosis", clauses: "C3.1–C3.3" },
  { id: "C4", title: "Six weeks of conservative care", clauses: "C4.1–C4.5" },
  { id: "C5", title: "Red-flag exception", clauses: "C5.1–C5.4" },
  { id: "C6", title: "No lumbar MRI in the last 12 months", clauses: "C6.1–C6.2" },
  { id: "C7", title: "Required documents", clauses: "C7.1–C7.3" },
] as const

/** C1–C7 drawn as a column of segments, like the lumbar spine the request is about. */
export function PolicySpine() {
  return (
    <div className="flex flex-col gap-8">
      <ol aria-label="CRHP-RAD-014 criteria" className="relative flex flex-col gap-1.5">
        <span aria-hidden className="absolute top-3 bottom-3 left-[27px] w-px bg-sidebar-border" />
        {CRITERIA.map((c) => (
          <li key={c.id} className="relative flex items-center gap-4">
            <span
              aria-hidden
              className="z-10 flex h-7 w-14 shrink-0 items-center justify-center rounded-md border border-primary/25 bg-card text-xs font-semibold text-primary tabular-nums"
            >
              {c.id}
            </span>
            <span className="flex min-w-0 flex-col">
              <span className="font-medium">
                <span className="sr-only">{c.id}: </span>
                {c.title}
              </span>
              <span className="text-xs text-muted-foreground tabular-nums">{c.clauses}</span>
            </span>
          </li>
        ))}
      </ol>
      <div className="flex flex-col gap-3">
        <p className="max-w-sm text-sm text-muted-foreground">
          Each criterion gets a status, with the document line behind it. You make the decision.
        </p>
        <div className="flex flex-wrap gap-2">
          <StatusChip status="met" />
          <StatusChip status="not_met" />
          <StatusChip status="unknown" />
          <StatusChip status="exception_applies" />
        </div>
      </div>
    </div>
  )
}
