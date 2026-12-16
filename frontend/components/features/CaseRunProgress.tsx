"use client"

import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  ExternalLinkIcon,
  LoaderCircleIcon,
  PlayIcon,
} from "lucide-react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useEffect, useRef } from "react"

import { PageHeader } from "@/components/features/PageHeader"
import { Button } from "@/components/ui/button"
import { useStartRun, type RunEvent } from "@/hooks/use-cases"

/** Plain names for the graph's steps (agents/graph.py). */
export const STEP_LABELS: Record<string, string> = {
  coordinator: "Plan the next step",
  intake_documents: "Read documents",
  search_policy: "Find policy clauses",
  assess_readiness: "Check criteria",
  draft_packet: "Draft cover letter",
  qa_packet: "Quality check",
  await_approval: "Ready for your review",
  finish: "Finish",
}

const STATUS_TEXT = {
  idle: "Not started",
  running: "Preparing",
  awaiting_approval: "Ready for your review",
  finished: "Finished",
  error: "Stopped",
} as const

/**
 * Starts the case's run when opened with ?start=1 and lists the finished steps as they arrive.
 * A placeholder for wireframe 3 (P-33).
 */
export function CaseRunProgress({ caseId }: { caseId: string }) {
  const router = useRouter()
  const wantStart = useSearchParams().get("start") === "1"
  const run = useStartRun(caseId)
  const { start } = run

  const startedFor = useRef<string | null>(null)

  useEffect(() => {
    if (!wantStart || startedFor.current === caseId) return
    // A timer, so React's development double effect starts the run once, not twice; the ref
    // keeps later renders (before the URL loses ?start=1) from starting it again.
    const timer = setTimeout(() => {
      startedFor.current = caseId
      void start()
      // Drop ?start=1 so a refresh does not start the run again.
      router.replace(`/cases/${encodeURIComponent(caseId)}`, { scroll: false })
    }, 0)
    return () => clearTimeout(timer)
  }, [wantStart, start, router, caseId])

  const steps = run.events.filter(
    (e): e is Extract<RunEvent, { type: "step_finished" }> =>
      e.type === "step_finished" && e.node !== "coordinator"
  )
  const inProgress = run.isRunning || (wantStart && run.status === "idle")

  return (
    <>
      <PageHeader
        title={caseId}
        description={inProgress ? STATUS_TEXT.running : STATUS_TEXT[run.status]}
        actions={
          run.traceUrl ? (
            <Button asChild variant="outline">
              <a href={run.traceUrl} target="_blank" rel="noreferrer">
                View trace
                <ExternalLinkIcon aria-hidden data-icon="inline-end" />
              </a>
            </Button>
          ) : null
        }
      />

      <section aria-labelledby="steps-heading" className="rounded-lg border bg-card p-6">
        <h2 id="steps-heading" className="mb-4 text-base font-semibold">
          Preparation steps
        </h2>

        <ol aria-live="polite" className="flex flex-col gap-3">
          {steps.map((s, i) => (
            <li key={`${s.node}-${i}`} className="flex items-center gap-2">
              <CircleCheckIcon aria-hidden className="size-4 text-success" />
              {STEP_LABELS[s.node] ?? s.node}
            </li>
          ))}
          {inProgress ? (
            <li className="flex items-center gap-2 text-muted-foreground">
              <LoaderCircleIcon
                aria-hidden
                className="size-4 animate-spin text-primary motion-reduce:animate-none"
              />
              Working on the next step…
            </li>
          ) : null}
          {!inProgress && run.status === "idle" ? (
            <li className="flex items-center gap-2 text-muted-foreground">
              <CircleDashedIcon aria-hidden className="size-4" />
              Preparation has not started in this window.
            </li>
          ) : null}
        </ol>

        {run.status === "error" && run.error ? (
          <div
            role="alert"
            className="mt-4 flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted px-3 py-3 text-sm"
          >
            <p className="flex gap-2">
              <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
              {run.error.code === "run_in_progress"
                ? "This case is already being prepared in another window. Wait for it to finish, then reload this page."
                : run.error.message}
            </p>
            <div>
              <Button type="button" variant="outline" onClick={() => void start()}>
                Start again
              </Button>
            </div>
          </div>
        ) : null}

        {run.status === "awaiting_approval" || run.status === "finished" ? (
          <p className="mt-4 flex items-center gap-2 text-sm">
            <CircleCheckIcon aria-hidden className="size-4 text-success" />
            {run.status === "awaiting_approval"
              ? "The packet is ready for your review. The review screen arrives with the next update."
              : "This case is finished."}
          </p>
        ) : null}

        {!inProgress && run.status === "idle" ? (
          <Button type="button" className="mt-4" onClick={() => void start()}>
            <PlayIcon aria-hidden data-icon="inline-start" />
            Start preparation
          </Button>
        ) : null}
      </section>

      <p className="mt-4 text-sm text-muted-foreground">
        You can leave this page; finished steps are kept.{" "}
        <Link href="/" className="font-medium text-primary underline-offset-4 hover:underline">
          Back to cases
        </Link>
      </p>
    </>
  )
}
