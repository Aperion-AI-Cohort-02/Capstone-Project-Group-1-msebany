"use client"

import {
  BanIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CircleAlertIcon,
  CircleCheckIcon,
  CircleXIcon,
  DownloadIcon,
  ScrollTextIcon,
  SearchXIcon,
  XIcon,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useCallback, useMemo, useState, type FormEvent, type ReactNode } from "react"

import { EmptyState } from "@/components/features/EmptyState"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { useAdminUser, useAuditLog } from "@/hooks/use-admin"
import { personName } from "@/lib/admin-users"
import type { AuditEvent } from "@/lib/api/client"
import {
  AUDIT_ACTION_LABELS,
  AUDIT_PAGE_SIZE,
  auditCsvHref,
  auditDetails,
  auditEventLabel,
  auditFiltersFromSearch,
  auditFiltersToQuery,
  auditHref,
  browserTimeZone,
  formatAuditTime,
  formatAuditTimeLong,
  isAuditFiltered,
  OUTCOME_LABELS,
  type AuditFilters,
} from "@/lib/audit-labels"
import { cn } from "@/lib/utils"

export const MAX_EXPORT_ROWS = 10_000
const FIELD = "flex flex-col gap-1"
const LABEL = "text-xs font-medium text-muted-foreground"
const SELECT =
  "h-8 rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50 dark:bg-input/30"
// Narrow screens (768 px): no From column, and the result sits under the action.
const WIDE_CELL = "hidden lg:table-cell"
const LINK =
  "rounded-sm text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"

const ACTIONS = Object.entries(AUDIT_ACTION_LABELS).sort(([, a], [, b]) => a.localeCompare(b))

type Look = { icon: LucideIcon; chip: string; iconColor: string }
const OUTCOME_LOOK: Record<AuditEvent["outcome"], Look> = {
  success: {
    icon: CircleCheckIcon,
    chip: "bg-success-muted border-success/30",
    iconColor: "text-success",
  },
  failure: {
    icon: CircleXIcon,
    chip: "bg-destructive-muted border-destructive/30",
    iconColor: "text-destructive",
  },
  denied: { icon: BanIcon, chip: "bg-warning-muted border-warning/40", iconColor: "text-warning" },
}

/**
 * The audit log (guide ch. 9, /admin/audit): filters by days, who, action and target (and,
 * from a user's page, everything about one person), newest first, 50 a page, a details panel
 * for each row and a CSV export of the same filters. Read-only: there is nothing to edit.
 * Every filter lives in the URL, so a reload or a shared link shows the same rows. Times are
 * in the browser's time zone (`timeZone` for tests).
 */
export function AdminAuditView({ timeZone }: { timeZone?: string } = {}) {
  const router = useRouter()
  const search = useSearchParams()
  const filters = useMemo(() => auditFiltersFromSearch(search), [search])
  const query = useMemo(() => auditFiltersToQuery(filters), [filters])
  const log = useAuditLog(query)
  const [open, setOpen] = useState<AuditEvent | null>(null)
  const zone = timeZone ?? browserTimeZone()

  const go = useCallback(
    (changes: Parameters<typeof auditHref>[1]) =>
      router.replace(auditHref(search, changes), { scroll: false }),
    [router, search]
  )
  const clear = () => router.replace("/admin/audit", { scroll: false })

  const total = log.data?.total ?? 0
  const offset = query.offset ?? 0
  const filtered = isAuditFiltered(filters)
  const page = filters.page ?? 1

  return (
    <section aria-labelledby="audit-heading" className="flex flex-col gap-4">
      <h2 id="audit-heading" className="sr-only">
        Audit entries
      </h2>

      <AuditFilterBar
        // A new URL (Clear, View all, back button) resets the text fields.
        key={search.toString()}
        filters={filters}
        onChange={go}
      />

      {filters.user ? (
        <PersonFilter userId={filters.user} onRemove={() => go({ user: null })} />
      ) : null}

      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
        <p>Newest first, {AUDIT_PAGE_SIZE} a page. Select a row to see its details.</p>
        <div className="flex items-center gap-3">
          {log.data ? (
            <p aria-live="polite" className="tabular-nums">
              {total === 1 ? "1 entry" : `${total.toLocaleString("en-GB")} entries`}
            </p>
          ) : null}
          <Button asChild variant="outline" size="sm">
            <a href={auditCsvHref(filters)} download>
              <DownloadIcon aria-hidden data-icon="inline-start" />
              Export CSV
            </a>
          </Button>
        </div>
      </div>

      {log.data && total > MAX_EXPORT_ROWS ? (
        <p className="text-sm text-muted-foreground">
          The CSV holds the newest {MAX_EXPORT_ROWS.toLocaleString("en-GB")} entries. Narrow the
          dates to export older ones.
        </p>
      ) : null}

      {log.isError ? (
        <div
          role="alert"
          className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted p-4 text-sm"
        >
          <p className="flex gap-2">
            <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
            <span className="flex flex-col gap-1">
              <span className="font-medium">Could not load the audit log.</span>
              <span>{log.error.message}</span>
              <span>Check your connection and that the service is running, then try again.</span>
            </span>
          </p>
          <div>
            <Button type="button" variant="outline" onClick={() => void log.refetch()}>
              Retry
            </Button>
          </div>
        </div>
      ) : log.data && total === 0 ? (
        <EmptyState
          icon={filtered ? SearchXIcon : ScrollTextIcon}
          title={filtered ? "No entries match" : "Nothing recorded yet"}
          action={
            filtered ? (
              <Button type="button" variant="outline" onClick={clear}>
                Clear the filters
              </Button>
            ) : undefined
          }
        >
          {filtered
            ? "Try a wider date range, or another person, action or target."
            : "Sign-ins, account changes and case decisions appear here as they happen."}
        </EmptyState>
      ) : (
        <div className="rounded-lg border bg-card">
          <Table aria-busy={log.isPending || undefined} aria-label="Audit log">
            <TableHeader>
              <TableRow className="hover:bg-transparent">
                <TableHead className="px-4">
                  Time <span className="font-normal text-muted-foreground">({zone})</span>
                </TableHead>
                <TableHead className="px-4">Who</TableHead>
                <TableHead className="px-4">Action</TableHead>
                <TableHead className="px-4">Target</TableHead>
                <TableHead className={cn("px-4", WIDE_CELL)}>Result</TableHead>
                <TableHead className={cn("px-4", WIDE_CELL)}>From</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {log.isPending
                ? Array.from({ length: 6 }, (_, i) => <SkeletonRow key={i} />)
                : log.data?.items.map((event) => (
                    <AuditRow
                      key={event.id}
                      event={event}
                      timeZone={zone}
                      onOpen={() => setOpen(event)}
                    />
                  ))}
            </TableBody>
          </Table>
        </div>
      )}

      {log.data && total > AUDIT_PAGE_SIZE ? (
        <nav aria-label="Pages" className="flex items-center justify-end gap-2 text-sm">
          <span className="mr-2 text-muted-foreground tabular-nums">
            Showing {offset + 1}–{Math.min(offset + AUDIT_PAGE_SIZE, total)} of {total}
          </span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={page <= 1}
            onClick={() => go({ page: page - 1 })}
          >
            <ChevronLeftIcon aria-hidden data-icon="inline-start" />
            Previous
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            disabled={offset + AUDIT_PAGE_SIZE >= total}
            onClick={() => go({ page: page + 1 })}
          >
            Next
            <ChevronRightIcon aria-hidden data-icon="inline-end" />
          </Button>
        </nav>
      ) : null}

      <AuditDetails event={open} timeZone={zone} onClose={() => setOpen(null)} />
    </section>
  )
}

function AuditFilterBar({
  filters,
  onChange,
}: {
  filters: AuditFilters
  onChange: (changes: Parameters<typeof auditHref>[1]) => void
}) {
  const [actor, setActor] = useState(filters.actor ?? "")
  const [target, setTarget] = useState(filters.target ?? "")
  const backwards = !!filters.from && !!filters.to && filters.to < filters.from

  // Text filters apply on Enter or when the field is left; dates and actions at once.
  const applyText = () => {
    const a = actor.trim()
    const t = target.trim()
    if (a !== (filters.actor ?? "") || t !== (filters.target ?? "")) {
      onChange({ actor: a || null, target: t || null })
    }
  }
  const onSubmit = (e: FormEvent) => {
    e.preventDefault()
    applyText()
  }

  return (
    <form
      onSubmit={onSubmit}
      role="search"
      aria-label="Filter the audit log"
      className="flex flex-col gap-2"
    >
      <div className="flex flex-wrap items-end gap-3">
        <div className={FIELD}>
          <label htmlFor="audit-from" className={LABEL}>
            From
          </label>
          <Input
            id="audit-from"
            type="date"
            value={filters.from ?? ""}
            onChange={(e) => onChange({ from: e.target.value || null })}
            className="h-8 w-36"
          />
        </div>
        <div className={FIELD}>
          <label htmlFor="audit-to" className={LABEL}>
            To
          </label>
          <Input
            id="audit-to"
            type="date"
            value={filters.to ?? ""}
            min={filters.from}
            aria-invalid={backwards || undefined}
            aria-describedby={backwards ? "audit-to-error" : undefined}
            onChange={(e) => onChange({ to: e.target.value || null })}
            className="h-8 w-36"
          />
        </div>
        <div className={FIELD}>
          <label htmlFor="audit-actor" className={LABEL}>
            Who
          </label>
          <Input
            id="audit-actor"
            type="search"
            value={actor}
            onChange={(e) => setActor(e.target.value)}
            onBlur={applyText}
            placeholder="Any username"
            autoComplete="off"
            maxLength={64}
            className="h-8 w-36"
          />
        </div>
        <div className={FIELD}>
          <label htmlFor="audit-action" className={LABEL}>
            Action
          </label>
          <select
            id="audit-action"
            className={cn(SELECT, "w-48")}
            value={filters.action ?? ""}
            onChange={(e) => onChange({ action: e.target.value || null })}
          >
            <option value="">Any action</option>
            {ACTIONS.map(([action, label]) => (
              <option key={action} value={action}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div className={FIELD}>
          <label htmlFor="audit-target" className={LABEL}>
            Target
          </label>
          <Input
            id="audit-target"
            type="search"
            value={target}
            onChange={(e) => setTarget(e.target.value)}
            onBlur={applyText}
            placeholder="Username or case id"
            autoComplete="off"
            maxLength={100}
            className="h-8 w-40"
          />
        </div>
        {/* Enter in a text field submits; the button is for pointer users. */}
        <Button type="submit" variant="secondary" size="sm" className="h-8">
          Apply
        </Button>
      </div>
      {backwards ? (
        <p id="audit-to-error" role="alert" className="text-sm text-destructive">
          “To” is before “From”, so nothing can match. Pick a later “To” date.
        </p>
      ) : null}
    </form>
  )
}

/** "Showing everything about A. Reviewer (reviewer1)" with a way back to the whole log. */
function PersonFilter({ userId, onRemove }: { userId: string; onRemove: () => void }) {
  const user = useAdminUser(userId)
  const name = user.data ? personName(user.data) : userId
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/40 px-3 py-2 text-sm">
      <span>
        Everything done by or to <span className="font-medium">{name}</span>
      </span>
      <Button type="button" variant="ghost" size="sm" onClick={onRemove}>
        <XIcon aria-hidden data-icon="inline-start" />
        Show everyone
      </Button>
    </div>
  )
}

function OutcomeChip({ outcome }: { outcome: AuditEvent["outcome"] }) {
  const look = OUTCOME_LOOK[outcome]
  const Icon = look.icon
  return (
    <span
      data-outcome={outcome}
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap text-foreground",
        look.chip
      )}
    >
      <Icon aria-hidden className={cn("size-3.5", look.iconColor)} />
      {OUTCOME_LABELS[outcome]}
    </span>
  )
}

function targetHref(event: AuditEvent): string | null {
  if (!event.target_id) return null
  if (event.target_type === "user") return `/admin/users/${encodeURIComponent(event.target_id)}`
  if (event.target_type === "case") return `/cases/${encodeURIComponent(event.target_id)}`
  return null
}

function Target({ event }: { event: AuditEvent }) {
  const label = event.target_label ?? event.target_id
  if (!label) return <Nobody />
  const href = targetHref(event)
  return href ? (
    <Link href={href} className={LINK} onClick={(e) => e.stopPropagation()}>
      {label}
    </Link>
  ) : (
    <>{label}</>
  )
}

function Nobody() {
  return (
    <span className="text-muted-foreground">
      <span aria-hidden>—</span>
      <span className="sr-only">none</span>
    </span>
  )
}

function AuditRow({
  event,
  timeZone,
  onOpen,
}: {
  event: AuditEvent
  timeZone: string
  onOpen: () => void
}) {
  const label = auditEventLabel(event)
  return (
    <TableRow className="cursor-pointer" onClick={onOpen}>
      <TableCell className="px-4 whitespace-normal text-muted-foreground tabular-nums lg:whitespace-nowrap">
        <time dateTime={event.at}>{formatAuditTime(event.at, timeZone)}</time>
      </TableCell>
      <TableCell className="px-4 break-all whitespace-normal lg:break-normal">
        {event.actor_username ?? <Nobody />}
      </TableCell>
      <TableCell className="px-4 whitespace-normal">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onOpen()
          }}
          // Starts with the visible words (WCAG 2.5.3, label in name).
          aria-label={`${label}, show details`}
          className="rounded-sm text-left font-medium outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          {label}
        </button>
        <div className="mt-1 lg:hidden">
          <OutcomeChip outcome={event.outcome} />
        </div>
      </TableCell>
      <TableCell className="px-4 break-all whitespace-normal lg:break-normal lg:whitespace-nowrap">
        <Target event={event} />
      </TableCell>
      <TableCell className={cn("px-4", WIDE_CELL)}>
        <OutcomeChip outcome={event.outcome} />
      </TableCell>
      <TableCell className={cn("px-4 text-muted-foreground tabular-nums", WIDE_CELL)}>
        {event.ip ?? <Nobody />}
      </TableCell>
    </TableRow>
  )
}

function AuditDetails({
  event,
  timeZone,
  onClose,
}: {
  event: AuditEvent | null
  timeZone: string
  onClose: () => void
}) {
  // Keep the last event while the panel slides out.
  const [shown, setShown] = useState<AuditEvent | null>(event)
  if (event && event !== shown) setShown(event)
  const e = event ?? shown
  const rows: [string, ReactNode][] = e
    ? [
        ["When", formatAuditTimeLong(e.at, timeZone)],
        [
          "Who",
          e.actor_username ? (
            <>
              {e.actor_username}
              {e.actor_id ? <span className="text-muted-foreground"> ({e.actor_id})</span> : null}
            </>
          ) : (
            "Nobody signed in"
          ),
        ],
        [
          "Action",
          <code key="a" className="text-xs">
            {e.action}
          </code>,
        ],
        [
          "Target",
          e.target_type ? (
            <>
              <Target event={e} />{" "}
              <span className="text-muted-foreground">
                ({e.target_type}
                {e.target_id && e.target_id !== e.target_label ? `, ${e.target_id}` : ""})
              </span>
            </>
          ) : (
            "None"
          ),
        ],
        ["Result", <OutcomeChip key="o" outcome={e.outcome} />],
        ["IP address", e.ip ?? "Not recorded"],
        ["Browser", e.user_agent ?? "Not recorded"],
        ...auditDetails(e),
      ]
    : []
  return (
    <Sheet open={!!event} onOpenChange={(o) => (o ? null : onClose())}>
      <SheetContent className="w-full sm:max-w-md">
        <SheetHeader>
          <SheetTitle>{e ? auditEventLabel(e) : "Entry"}</SheetTitle>
          <SheetDescription>
            Audit entries are kept as written and can’t be changed.
          </SheetDescription>
        </SheetHeader>
        <dl className="grid grid-cols-[8rem_1fr] gap-x-4 gap-y-3 px-4 text-sm">
          {rows.map(([term, value]) => (
            <div key={term} className="contents">
              <dt className="text-muted-foreground">{term}</dt>
              <dd className="min-w-0 break-words">{value}</dd>
            </div>
          ))}
        </dl>
      </SheetContent>
    </Sheet>
  )
}

function SkeletonRow() {
  return (
    <TableRow className="hover:bg-transparent">
      <TableCell className="px-4">
        <Skeleton className="h-4 w-28" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-20" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-44" />
      </TableCell>
      <TableCell className="px-4">
        <Skeleton className="h-4 w-24" />
      </TableCell>
      <TableCell className={cn("px-4", WIDE_CELL)}>
        <Skeleton className="h-6 w-20" />
      </TableCell>
      <TableCell className={cn("px-4", WIDE_CELL)}>
        <Skeleton className="h-4 w-24" />
      </TableCell>
    </TableRow>
  )
}

export function AdminAuditSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading the audit log">
      <Skeleton className="h-14 w-full" />
      <Skeleton className="h-80 w-full" />
    </div>
  )
}
