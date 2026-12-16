"use client"

import {
  CircleAlertIcon,
  ExternalLinkIcon,
  FileTextIcon,
  QuoteIcon,
  ScanTextIcon,
} from "lucide-react"
import { cn } from "cn"
import { useEffect, useRef, type ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useDocumentPage } from "@/hooks/use-cases"
import {
  citationSpoken,
  displayFileName,
  type DocumentInfo,
  type SourceRef,
} from "@/lib/review-labels"

/**
 * Evidence viewer (P-34): the cited document's page as the numbered lines intake read
 * (GET /cases/{id}/documents/{doc_id}/text), with the cited line highlighted and scrolled into
 * view. PDFs also link to the original file. Document text is untrusted: React renders it as
 * plain text only, never as HTML.
 */
export function EvidenceViewer({
  caseId,
  cite,
  documents,
}: {
  caseId: string
  cite: SourceRef | null
  documents: DocumentInfo[]
}) {
  const doc = cite ? documents.find((d) => d.name === cite.file) : undefined
  return (
    <section aria-labelledby="source-heading" className="rounded-lg border bg-card p-4 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="source-heading" className="text-base font-semibold">
          Source
        </h2>
        {doc?.content_type === "application/pdf" ? (
          <Button asChild variant="outline" size="sm">
            <a
              href={`/api/cases/${encodeURIComponent(caseId)}/documents/${doc.id}`}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`Open original ${displayFileName(doc.name, documents)} (PDF, opens in a new tab)`}
            >
              Open original
              <ExternalLinkIcon aria-hidden data-icon="inline-end" />
            </a>
          </Button>
        ) : null}
      </div>
      <p aria-live="polite" className="mt-3 flex items-center gap-2 text-sm font-medium">
        {cite ? (
          <>
            <FileTextIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
            {citationSpoken(cite, documents)}
          </>
        ) : (
          <span className="font-normal text-muted-foreground">
            Choose a citation next to a criterion to see the line it comes from.
          </span>
        )}
      </p>
      {cite && !doc ? (
        <Notice>
          This document is not in the case&apos;s file list, so its text cannot be shown.
          <StoredQuote cite={cite} />
        </Notice>
      ) : null}
      {cite && doc ? <PageLines key={`${doc.id}`} caseId={caseId} cite={cite} doc={doc} /> : null}
    </section>
  )
}

function PageLines({ caseId, cite, doc }: { caseId: string; cite: SourceRef; doc: DocumentInfo }) {
  const query = useDocumentPage(caseId, doc.id, cite.page ?? null)
  const citedRef = useRef<HTMLLIElement | null>(null)
  const lines = query.data?.lines

  useEffect(() => {
    // Every click scrolls, even to the line already cited (the reviewer may have scrolled
    // away). "nearest" scrolls the line box first and the page only as far as needed.
    // Instant, not smooth: a smooth scroll cut short by the next click (or by scrolling the
    // clicked button into view) can leave the cited line off screen.
    citedRef.current?.scrollIntoView?.({ block: "nearest" })
  }, [lines, cite])

  if (query.isPending) {
    return (
      <div className="mt-3 flex flex-col gap-2" aria-busy="true" aria-label="Loading document text">
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-4 w-full" />
        ))}
      </div>
    )
  }

  if (query.isError) {
    return (
      <div
        role="alert"
        className="mt-3 flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted p-3 text-sm"
      >
        <p className="flex gap-2">
          <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
          <span className="flex flex-col gap-1">
            <span className="font-medium">Could not load the document text.</span>
            <span>{query.error.message}</span>
            <span>Check your connection, then try again.</span>
          </span>
        </p>
        <StoredQuote cite={cite} />
        <div>
          <Button type="button" variant="outline" onClick={() => void query.refetch()}>
            Retry
          </Button>
        </div>
      </div>
    )
  }

  const found = lines!.some((ln) => ln.number === cite.line)
  const hasOcr = lines!.some((ln) => ln.ocr)
  const where = query.data.page != null ? `, page ${query.data.page}` : ""
  return (
    <div className="mt-3 flex flex-col gap-2 text-sm">
      {cite.line != null && !found ? (
        <Notice>
          Line {cite.line} is not on this page.
          <StoredQuote cite={cite} />
        </Notice>
      ) : null}
      {hasOcr ? (
        <p className="flex items-center gap-2 text-muted-foreground">
          <ScanTextIcon aria-hidden className="size-4 shrink-0" />
          Read by OCR: the text may contain recognition errors.
        </p>
      ) : null}
      {lines!.length === 0 ? (
        <p className="text-muted-foreground">No text was found on this page.</p>
      ) : (
        <div
          role="region"
          tabIndex={0}
          aria-label={`Text of ${displayFileName(doc.name, [doc])}${where}`}
          className="max-h-96 overflow-y-auto rounded-md border bg-background font-mono text-xs leading-relaxed focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:outline-none"
        >
          <ol className="py-2">
            {lines!.map((ln) => {
              const cited = ln.number === cite.line
              return (
                <li
                  key={ln.number}
                  ref={cited ? citedRef : undefined}
                  data-line={ln.number}
                  aria-current={cited ? "true" : undefined}
                  className={cn(
                    // scroll-mt: clear of the sticky top bar when the page scrolls
                    "grid scroll-mt-20 grid-cols-[3rem_minmax(0,1fr)] gap-2 px-2 py-0.5",
                    cited && "bg-warning-muted font-semibold shadow-[inset_3px_0_0_var(--warning)]"
                  )}
                >
                  <span className="text-right text-muted-foreground tabular-nums select-none">
                    {cited ? <span className="sr-only">Cited line </span> : null}
                    {ln.number}
                  </span>
                  <span className="break-words whitespace-pre-wrap">
                    {ln.text}
                    {cited ? (
                      <span className="ml-2 inline-flex items-center gap-1 rounded-sm border border-warning/40 px-1 font-sans text-[0.7rem] font-medium">
                        <QuoteIcon aria-hidden className="size-3" />
                        Cited
                      </span>
                    ) : null}
                  </span>
                </li>
              )
            })}
          </ol>
        </div>
      )}
    </div>
  )
}

function Notice({ children }: { children: ReactNode }) {
  return (
    <div className="mt-3 flex flex-col gap-2 rounded-lg border border-warning/40 bg-warning-muted p-3 text-sm">
      {children}
    </div>
  )
}

/** The quote stored with the citation, shown when the page itself cannot be. */
function StoredQuote({ cite }: { cite: SourceRef }) {
  return cite.quote ? (
    <blockquote className="border-l-2 border-primary pl-3 whitespace-pre-wrap">
      {cite.quote}
    </blockquote>
  ) : (
    <p className="text-muted-foreground">No quote was stored for this line.</p>
  )
}
