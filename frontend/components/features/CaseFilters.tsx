"use client"

import { XIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import type { CaseListParams } from "@/hooks/use-cases"
import {
  CASE_STATUS_LABELS,
  CASE_STATUSES,
  isFiltered,
  RISK_FILTERS,
  RISK_LABELS,
  ROUTE_FILTERS,
} from "@/lib/case-list"
import { ROUTE_LABELS } from "@/lib/review-labels"

type FilterKey = "status" | "route" | "risk"

const SELECT =
  "h-8 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"

/** Status, route and risk filters (native selects: keyboard and screen readers for free). */
export function CaseFilters({
  params,
  onChange,
  onClear,
}: {
  params: CaseListParams
  onChange: (key: FilterKey, value: string | null) => void
  onClear: () => void
}) {
  return (
    <div role="group" aria-label="Filter cases" className="flex flex-wrap items-end gap-3">
      <Filter
        id="filter-status"
        label="Status"
        value={params.status ?? ""}
        options={CASE_STATUSES.map((s) => [s, CASE_STATUS_LABELS[s]])}
        onChange={(v) => onChange("status", v)}
      />
      <Filter
        id="filter-route"
        label="Route"
        value={params.route ?? ""}
        options={ROUTE_FILTERS.map((r) => [r, ROUTE_LABELS[r]])}
        onChange={(v) => onChange("route", v)}
      />
      <Filter
        id="filter-risk"
        label="Risk"
        value={params.risk ?? ""}
        options={RISK_FILTERS.map((r) => [r, RISK_LABELS[r]])}
        onChange={(v) => onChange("risk", v)}
      />
      {isFiltered(params) ? (
        <Button type="button" variant="ghost" onClick={onClear}>
          <XIcon aria-hidden data-icon="inline-start" />
          Clear filters
        </Button>
      ) : null}
    </div>
  )
}

function Filter({
  id,
  label,
  value,
  options,
  onChange,
}: {
  id: string
  label: string
  value: string
  options: [string, string][]
  onChange: (value: string | null) => void
}) {
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <select
        id={id}
        value={value}
        onChange={(e) => onChange(e.target.value || null)}
        className={SELECT}
      >
        <option value="">All</option>
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </div>
  )
}
