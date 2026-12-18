"use client"

import {
  ChevronLeftIcon,
  ChevronRightIcon,
  CircleAlertIcon,
  FilePlus2Icon,
  InboxIcon,
  SearchXIcon,
} from "lucide-react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useCallback, useMemo } from "react"

import { CaseFilters } from "@/components/features/CaseFilters"
import { CaseTable } from "@/components/features/CaseTable"
import { EmptyState } from "@/components/features/EmptyState"
import { useCan } from "@/components/features/SessionRoleProvider"
import { KpiCards } from "@/components/features/KpiCards"
import { Button } from "@/components/ui/button"
import { useCaseKpis, useCases } from "@/hooks/use-cases"
import {
  isFiltered,
  listParamsFromSearch,
  nextSort,
  withParams,
  type SortKey,
} from "@/lib/case-list"

/** The dashboard (wireframe 1): queue counts, filters and the sortable case list. Every
 * choice is kept in the URL, so a reload or a shared link shows the same view. */
export function CasesDashboard() {
  const router = useRouter()
  const search = useSearchParams()
  const params = useMemo(() => listParamsFromSearch(search), [search])
  const list = useCases(params)
  const kpis = useCaseKpis()

  const go = useCallback(
    (changes: Record<string, string | number | null>) =>
      router.replace(withParams(search, changes), { scroll: false }),
    [router, search]
  )
  const onSort = (key: SortKey) => go(nextSort(params, key))

  const total = list.data?.total ?? 0
  const pageSize = list.data?.page_size ?? 20
  const page = list.data?.page ?? params.page ?? 1
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const filtered = isFiltered(params)
  const noCasesAtAll = !filtered && list.data?.total === 0

  return (
    <>
      {noCasesAtAll ? null : (
        <KpiCards
          kpis={kpis.data}
          loading={kpis.isPending}
          params={params}
          onToggle={(kpi, active) =>
            go(
              active
                ? Object.fromEntries(Object.keys(kpi.filter).map((k) => [k, null]))
                : { status: null, route: null, risk: null, ...kpi.filter }
            )
          }
        />
      )}

      {noCasesAtAll ? (
        <EmptyState icon={InboxIcon} title="No cases yet" action={<NewCaseButton />}>
          <NoCasesText />
        </EmptyState>
      ) : (
        <section aria-labelledby="cases-heading" className="flex flex-col gap-4">
          <div className="flex flex-wrap items-end justify-between gap-3">
            <h2 id="cases-heading" className="sr-only">
              Case list
            </h2>
            <CaseFilters
              params={params}
              onChange={(key, value) => go({ [key]: value })}
              onClear={() => go({ status: null, route: null, risk: null, q: null })}
            />
            {list.data ? (
              <p className="text-sm text-muted-foreground" aria-live="polite">
                {total === 1 ? "1 case" : `${total} cases`}
                {params.q ? ` matching “${params.q}”` : ""}
              </p>
            ) : null}
          </div>

          {list.isError ? (
            <div
              role="alert"
              className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted p-4 text-sm"
            >
              <p className="flex gap-2">
                <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
                <span className="flex flex-col gap-1">
                  <span className="font-medium">Could not load the cases.</span>
                  <span>{list.error.message}</span>
                  <span>
                    Check your connection and that the service is running, then try again.
                  </span>
                </span>
              </p>
              <div>
                <Button type="button" variant="outline" onClick={() => void list.refetch()}>
                  Retry
                </Button>
              </div>
            </div>
          ) : filtered && list.data?.total === 0 ? (
            <EmptyState icon={SearchXIcon} title="No cases match these filters">
              {params.q
                ? "Check the case ID (for example case_026), or clear the filters."
                : "Try another status, route or risk, or clear the filters."}
            </EmptyState>
          ) : (
            <CaseTable
              items={list.data?.items ?? []}
              params={params}
              onSort={onSort}
              loading={list.isPending}
            />
          )}

          {list.data && pages > 1 ? (
            <nav aria-label="Pages" className="flex items-center justify-end gap-2 text-sm">
              <span className="mr-2 text-muted-foreground tabular-nums">
                Page {page} of {pages}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page <= 1}
                onClick={() => go({ page: page - 1 > 1 ? page - 1 : null })}
              >
                <ChevronLeftIcon aria-hidden data-icon="inline-start" />
                Previous
              </Button>
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={page >= pages}
                onClick={() => go({ page: page + 1 })}
              >
                Next
                <ChevronRightIcon aria-hidden data-icon="inline-end" />
              </Button>
            </nav>
          ) : null}
        </section>
      )}
    </>
  )
}

function NoCasesText() {
  return useCan("cases:create")
    ? "Upload your first one: a clinic's documents, or one of the synthetic sample cases."
    : "Cases appear here once a reviewer adds one."
}

/** Hidden from roles without cases:create (viewers); /api/uploads and FastAPI refuse anyway. */
export function NewCaseButton() {
  const canCreate = useCan("cases:create")
  if (!canCreate) return null
  return (
    <Button asChild>
      <Link href="/cases/new">
        <FilePlus2Icon aria-hidden />
        New case
      </Link>
    </Button>
  )
}
