"use client"

import {
  CircleCheckIcon,
  ClipboardCheckIcon,
  FileQuestionIcon,
  TriangleAlertIcon,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"

import { Skeleton } from "@/components/ui/skeleton"
import type { CaseListParams } from "@/hooks/use-cases"
import type { CaseKpis } from "@/lib/api/client"
import { cn } from "@/lib/utils"

type Kpi = {
  key: keyof Omit<CaseKpis, "total">
  label: string
  icon: LucideIcon
  iconColor: string
  /** The table filter the card applies (and shows as pressed when it is on). */
  filter: Partial<Pick<CaseListParams, "status" | "route" | "risk">>
}

export const KPIS: readonly Kpi[] = [
  {
    key: "awaiting_review",
    label: "Awaiting review",
    icon: ClipboardCheckIcon,
    iconColor: "text-info",
    filter: { status: "awaiting_approval" },
  },
  {
    key: "missing_documents",
    label: "Missing documents",
    icon: FileQuestionIcon,
    iconColor: "text-warning",
    filter: { route: "request_documents" },
  },
  {
    key: "high_risk",
    label: "High return risk",
    icon: TriangleAlertIcon,
    iconColor: "text-destructive",
    filter: { risk: "high" },
  },
  {
    key: "approved",
    label: "Approved",
    icon: CircleCheckIcon,
    iconColor: "text-success",
    filter: { status: "saved" },
  },
]

export function isKpiActive(kpi: Kpi, params: CaseListParams): boolean {
  return Object.entries(kpi.filter).every(([k, v]) => params[k as keyof CaseListParams] === v)
}

/**
 * The queue at a glance (wireframe 1): one strip of four counts over every case. Each count is
 * a toggle that filters the table below; color always comes with an icon and words.
 */
export function KpiCards({
  kpis,
  loading,
  params,
  onToggle,
}: {
  kpis: CaseKpis | undefined
  loading: boolean
  params: CaseListParams
  onToggle: (kpi: Kpi, active: boolean) => void
}) {
  return (
    <section aria-label="Queue summary" className="mb-6">
      <ul className="grid grid-cols-2 overflow-hidden rounded-lg border bg-card lg:grid-cols-4">
        {KPIS.map((kpi, i) => {
          const active = isKpiActive(kpi, params)
          const Icon = kpi.icon
          const value = kpis?.[kpi.key]
          return (
            <li
              key={kpi.key}
              className={cn(
                "border-border",
                i % 2 === 1 && "border-l",
                i >= 2 && "border-t lg:border-t-0",
                i === 2 && "lg:border-l"
              )}
            >
              <button
                type="button"
                aria-pressed={active}
                disabled={loading || value == null}
                onClick={() => onToggle(kpi, active)}
                className={cn(
                  "group relative flex h-full w-full flex-col gap-2 px-4 pt-4 pb-3 text-left outline-none focus-visible:z-10 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:ring-inset enabled:hover:bg-muted/60",
                  active && "bg-accent enabled:hover:bg-accent"
                )}
              >
                <span
                  aria-hidden
                  className={cn(
                    "absolute inset-x-0 top-0 h-0.5",
                    active ? "bg-primary" : "bg-transparent"
                  )}
                />
                <span className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Icon aria-hidden className={cn("size-4", kpi.iconColor)} />
                  {kpi.label}
                </span>
                {loading ? (
                  <Skeleton className="h-8 w-12" />
                ) : (
                  <span className="text-3xl leading-none font-semibold tracking-tight tabular-nums">
                    {value ?? "—"}
                  </span>
                )}
                <span className="text-xs text-muted-foreground">
                  {active ? "Filtering the list" : "Show in the list"}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
