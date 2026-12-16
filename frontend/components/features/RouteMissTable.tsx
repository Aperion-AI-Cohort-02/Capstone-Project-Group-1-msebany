import { ArrowUpRightIcon } from "lucide-react"
import Link from "next/link"

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import type { RouteMiss } from "@/hooks/use-evaluation"
import { ROUTE_LABELS, type Route } from "@/lib/review-labels"

const routeLabel = (r: string) => ROUTE_LABELS[r as Route] ?? r

/** Where a dev case is opened from: the New case screen with that sample preselected
 * (dataset folders are not app case ids; nothing is created until the reviewer starts it). */
export const sampleCaseHref = (caseId: string) => `/cases/new?sample=${encodeURIComponent(caseId)}`

/** Dev cases whose route differed from the reference answer (e2e evaluation). The case id
 * links to New case with that sample preselected. */
export function RouteMissTable({ misses }: { misses: RouteMiss[] }) {
  if (misses.length === 0) {
    return <p className="text-sm text-muted-foreground">Every dev case got the expected route.</p>
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead scope="col">Case</TableHead>
          <TableHead scope="col" className="whitespace-normal">
            Expected route
          </TableHead>
          <TableHead scope="col" className="whitespace-normal">
            Prepared route
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {misses.map((m) => (
          <TableRow key={m.case}>
            <TableCell>
              <Link
                href={sampleCaseHref(m.case)}
                className="inline-flex items-center gap-1 rounded-sm font-mono font-medium text-primary underline underline-offset-4 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
              >
                <span className="sr-only">{`Open ${m.case} in New case`}</span>
                <span aria-hidden>{m.case}</span>
                <ArrowUpRightIcon aria-hidden className="size-3.5" />
              </Link>
            </TableCell>
            <TableCell className="whitespace-normal">{routeLabel(m.expected)}</TableCell>
            <TableCell className="whitespace-normal">{routeLabel(m.got)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
