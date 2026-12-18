"use client"

import {
  ArrowLeftIcon,
  CircleAlertIcon,
  CircleCheckIcon,
  DownloadIcon,
  FileTextIcon,
  InfoIcon,
} from "lucide-react"
import Link from "next/link"

import { EmptyState } from "@/components/features/EmptyState"
import { PageHeader } from "@/components/features/PageHeader"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { packetPdfUrl, useCase, usePacket } from "@/hooks/use-cases"
import { ApiError, type CaseDetail, type Schemas } from "@/lib/api/client"
import { placeFootnotes } from "@/lib/packet-footnotes"
import { citationSpoken, reviewerLabel, ROUTE_LABELS, type DocumentInfo } from "@/lib/review-labels"

type PacketResponse = Schemas["PacketResponse"]
type LetterClaim = Schemas["LetterClaim"]

/** The same words as the disclaimer on every page of the PDF (agents/packet_pdf.py). */
export const PACKET_DISCLAIMER =
  "Administrative support only. This packet supports a prior-authorization request. It is not a medical decision and was not sent to any payer."

const POLICY_ID = "CRHP-RAD-014"

/**
 * Packet page (wireframe 5): the approved letter as a page with its cited claims as
 * footnotes, and the PDF download. GET /cases/{id}/packet is 404 until a reviewer approves.
 */
export function PacketPreview({ caseId }: { caseId: string }) {
  const packet = usePacket(caseId)
  const detail = useCase(caseId).data

  if (packet.isPending) return <PacketSkeleton />

  if (packet.isError) {
    if (packet.error instanceof ApiError && packet.error.status === 404) {
      return (
        <>
          <PageHeader title={`Packet for ${caseId}`} />
          <EmptyState
            icon={FileTextIcon}
            title="No approved packet yet"
            action={
              <Button asChild variant="outline">
                <Link href={`/cases/${encodeURIComponent(caseId)}`}>Open the case review</Link>
              </Button>
            }
          >
            A packet is saved when a reviewer approves the case. Review and approve it first.
          </EmptyState>
        </>
      )
    }
    return (
      <div
        role="alert"
        className="flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted p-4 text-sm"
      >
        <p className="flex gap-2">
          <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
          <span className="flex flex-col gap-1">
            <span className="font-medium">Could not load the packet for {caseId}.</span>
            <span>{packet.error.message}</span>
            <span>Check your connection, then try again.</span>
          </span>
        </p>
        <div>
          <Button type="button" variant="outline" onClick={() => void packet.refetch()}>
            Retry
          </Button>
        </div>
      </div>
    )
  }

  return <Packet caseId={caseId} data={packet.data} detail={detail} />
}

function Packet({
  caseId,
  data,
  detail,
}: {
  caseId: string
  data: PacketResponse
  detail: CaseDetail | undefined
}) {
  const documents = detail?.documents ?? []
  const claims = data.packet.claims
  const { parts, unplaced } = placeFootnotes(
    data.packet.letter_text,
    claims.map((c) => c.text)
  )

  return (
    <>
      <PageHeader
        title={`Packet for ${caseId}`}
        description={<ApprovalLine data={data} detail={detail} />}
        actions={
          <>
            <Button asChild variant="outline">
              <Link href={`/cases/${encodeURIComponent(caseId)}`}>
                <ArrowLeftIcon aria-hidden data-icon="inline-start" />
                Case review
              </Link>
            </Button>
            <Button asChild>
              <a href={packetPdfUrl(caseId)} download={`packet-${caseId}.pdf`}>
                <DownloadIcon aria-hidden data-icon="inline-start" />
                Download PDF
              </a>
            </Button>
          </>
        }
      />

      <p className="mb-6 flex gap-2 rounded-lg border border-info/30 bg-info-muted px-3 py-2 text-sm">
        <InfoIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
        {PACKET_DISCLAIMER}
      </p>

      <article
        aria-label="Letter preview"
        className="mx-auto w-full max-w-3xl rounded-lg border bg-card px-6 py-8 text-card-foreground shadow-sm sm:px-12 sm:py-12 md:min-h-[68rem]"
      >
        <p className="text-sm leading-relaxed whitespace-pre-wrap">
          {parts.map((part, i) =>
            "text" in part ? (
              <span key={i}>{part.text}</span>
            ) : (
              <sup key={i} id={`ref-${part.mark}`}>
                <a
                  href={`#fn-${part.mark}`}
                  className="rounded-sm px-0.5 font-medium text-primary underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  aria-label={`Citation ${part.mark}`}
                >
                  {part.mark}
                </a>
              </sup>
            )
          )}
        </p>

        {claims.length > 0 ? (
          <section aria-label="Citations" className="mt-10 border-t pt-4">
            <ol className="flex flex-col gap-2 text-xs text-muted-foreground">
              {claims.map((claim, i) => (
                <li key={i} id={`fn-${i + 1}`} className="flex gap-2">
                  <span className="w-5 shrink-0 text-right font-medium text-foreground tabular-nums">
                    {i + 1}
                  </span>
                  <span>
                    {footnoteText(claim, documents)}
                    {unplaced.includes(i + 1) ? " (not quoted in the letter text)" : null}
                  </span>
                </li>
              ))}
            </ol>
          </section>
        ) : null}
      </article>

      <p className="mx-auto mt-4 flex w-full max-w-3xl gap-2 text-sm text-muted-foreground">
        <FileTextIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
        <span>
          <span className="font-medium text-foreground">Also in the PDF:</span> readiness checklist,
          source index and approval record.
        </span>
      </p>
    </>
  )
}

function ApprovalLine({ data, detail }: { data: PacketResponse; detail: CaseDetail | undefined }) {
  const approval = detail?.approval
  const reviewer =
    approval?.decision === "approved" && approval.reviewer
      ? reviewerLabel(approval.reviewer, detail?.reviewer_account_closed)
      : null
  const when = formatWhen(approval?.decided_at ?? data.saved_at)
  return (
    <span className="flex flex-wrap items-center gap-x-4 gap-y-1">
      <span className="inline-flex items-center gap-1.5">
        <CircleCheckIcon aria-hidden className="size-4 text-success" />
        <span className="text-foreground">
          Approved{reviewer ? ` by ${reviewer}` : ""} on {when}
        </span>
      </span>
      <span>
        Route:{" "}
        <span className="font-medium text-foreground">
          {ROUTE_LABELS[data.packet.route] ?? data.route}
        </span>
      </span>
    </span>
  )
}

/** "referral.pdf, page 1, line 10; CRHP-RAD-014 §C2.1", repeated sources once. */
export function footnoteText(claim: LetterClaim, documents: DocumentInfo[] = []): string {
  const cites = [...new Set((claim.fact_sources ?? []).map((s) => citationSpoken(s, documents)))]
  const clauses = (claim.policy_clauses ?? []).map((c) => `${POLICY_ID} §${c}`)
  return [...cites, ...clauses].join("; ") || "No source cited"
}

function formatWhen(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short" }).format(date)
}

function PacketSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading packet">
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-4 w-80" />
      <Skeleton className="mx-auto h-[32rem] w-full max-w-3xl" />
    </div>
  )
}
