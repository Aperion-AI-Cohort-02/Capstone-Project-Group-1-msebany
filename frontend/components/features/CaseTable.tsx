"use client"

import { ArrowDownIcon, ArrowUpDownIcon, ArrowUpIcon } from "lucide-react"
import Link from "next/link"

import { CaseStatusChip } from "@/components/features/CaseStatusChip"
import { LEVEL_LOOK, type Level } from "@/components/features/RiskCard"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { CaseListParams } from "@/hooks/use-cases"
import type { CaseSummary } from "@/lib/api/client"
import { ariaSort, relativeTime, type SortKey } from "@/lib/case-list"
import { ROUTE_LABELS, type Route } from "@/lib/review-labels"
import { cn } from "@/lib/utils"

const ROUTE_CELL = "hidden lg:table-cell" // the first column to go on a narrow screen

/** The case list (wireframe 1): sortable headers, masked members, status as icon + text. */
export function CaseTable({
  items,
  params,
  onSort,
  loading = false,
  now,
}: {
  items: CaseSummary[]
  params: CaseListParams
  onSort: (key: SortKey) => void
  loading?: boolean
  now?: Date
}) {
  return (
    <div className="rounded-lg border bg-card">
      <Table aria-busy={loading || undefined} aria-label="Cases">
        <TableHeader>
          <TableRow className="hover:bg-transparent">
            <SortHead label="Case" sortKey="case" params={params} onSort={onSort} />
            <TableHead className="px-4">Member</TableHead>
            <SortHead label="Status" sortKey="status" params={params} onSort={onSort} />
            <SortHead
              label="Route"
              sortKey="route"
              params={params}
              onSort={onSort}
              className={ROUTE_CELL}
            />
            <SortHead label="Risk" sortKey="risk" params={params} onSort={onSort} />
            <SortHead label="Updated" sortKey="updated" params={params} onSort={onSort} />
          </TableRow>
        </TableHeader>
        <TableBody>
          {loading
            ? Array.from({ length: 5 }, (_, i) => <SkeletonRow key={i} />)
            : items.map((c) => <CaseRow key={c.case_id} item={c} now={now} />)}
        </TableBody>
      </Table>
    </div>
  )
}

function SortHead({
  label,
  sortKey,
  params,
  onSort,
  className,
}: {
  label: string
  sortKey: SortKey
  params: CaseListParams
  onSort: (key: SortKey) => void
  className?: string
}) {
  const sorted = ariaSort(params, sortKey)
  const Icon =
    sorted === "ascending" ? ArrowUpIcon : sorted === "descending" ? ArrowDownIcon : ArrowUpDownIcon
  return (
    <TableHead aria-sort={sorted} className={cn("px-2", className)}>
      <button
        type="button"
        onClick={() => onSort(sortKey)}
        className={cn(
          "inline-flex h-8 items-center gap-1.5 rounded-md px-2 font-medium outline-none hover:bg-muted focus-visible:ring-3 focus-visible:ring-ring/50",
          sorted === "none" ? "text-muted-foreground" : "text-foreground"
        )}
      >
        {label}
        <Icon
          aria-hidden
          className={cn("size-3.5", sorted === "none" && "text-muted-foreground/70")}
        />
        <span className="sr-only">
          {sorted === "none" ? ", sort" : `, sorted ${sorted}; change order`}
        </span>
      </button>
    </TableHead>
  )
}

function CaseRow({ item, now }: { item: CaseSummary; now?: Date }) {
  const updated = new Date(item.updated_at)
  return (
    <TableRow>
      <TableCell className="px-4 font-medium">
        <Link
          href={`/cases/${encodeURIComponent(item.case_id)}`}
          className="rounded-sm text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {item.case_id}
        </Link>
      </TableCell>
      <TableCell className="px-4">
        {item.member ? (
          <span>
            <span aria-hidden>{item.member}</span>
            <span className="sr-only">
              Initials {item.member.replace(/[.•]/g, "").split(/\s+/).join(" ")}
            </span>
          </span>
        ) : (
          <NotYet>Not read yet</NotYet>
        )}
      </TableCell>
      <TableCell className="px-4">
        <CaseStatusChip status={item.status} />
      </TableCell>
      <TableCell className={cn("px-4", ROUTE_CELL)}>
        {item.route ? (
          (ROUTE_LABELS[item.route as Route] ?? item.route)
        ) : (
          <NotYet>Not decided</NotYet>
        )}
      </TableCell>
      <TableCell className="px-4">
        <RiskValue label={item.risk} score={item.risk_score} />
      </TableCell>
      <TableCell className="px-4 whitespace-nowrap text-muted-foreground">
        <time dateTime={item.updated_at} title={updated.toLocaleString()}>
          {relativeTime(updated, now)}
        </time>
      </TableCell>
    </TableRow>
  )
}

function RiskValue({ label, score }: { label: string | null; score?: number | null }) {
  if (label !== "low" && label !== "medium" && label !== "high") return <NotYet>—</NotYet>
  const look = LEVEL_LOOK[label as Level]
  const Icon = look.icon
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap" data-risk={label}>
      <Icon aria-hidden className={cn("size-4", look.tone)} />
      {look.label}
      {score != null ? (
        <span className="text-muted-foreground tabular-nums">{score.toFixed(2)}</span>
      ) : null}
    </span>
  )
}

function NotYet({ children }: { children: string }) {
  return <span className="text-muted-foreground">{children}</span>
}

function SkeletonRow() {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell className="px-4">
        <Skeleton className="h-4 w-20" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-14" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-6 w-28" />
      </TableCell>
      <TableCell className={cn("px-4", ROUTE_CELL)}>
        <Skeleton className="h-4 w-24" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-20" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-16" />
      </TableCell>
    </TableRow>
  )
}
