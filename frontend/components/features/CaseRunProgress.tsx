"use client"

import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  ExternalLinkIcon,
  InfoIcon,
  LoaderCircleIcon,
  PlayIcon,
  RefreshCwIcon,
} from "lucide-react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useEffect, useRef, type ReactNode } from "react"

import { PageHeader } from "@/components/features/PageHeader"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { useCaseRun, type RunMode } from "@/hooks/use-cases"
import {
  announceStep,
  buildTimeline,
  formatDuration,
  STEP_LABELS,
  type TimelineStep,
} from "@/lib/run-timeline"
import { cn } from "@/lib/utils"

export { STEP_LABELS }

const numberFormat = new Intl.NumberFormat("en-US")

/**
 * The processing screen (wireframe 3): the run's steps as they finish, with durations, a
 * one-line result per step, the tokens used and a link to the trace. Opened with ?start=1
 * (from the New case screen) it starts the run; opened later, or reloaded mid-run, it reads
 * GET /cases/{id}/status and follows or continues the run (hooks/use-cases.ts useCaseRun).
 */
export function CaseRunProgress({ caseId }: { caseId: string }) {
  const router = useRouter()
  const wantStart = useSearchParams().get("start") === "1"
  const r = useCaseRun(caseId, { autoStart: wantStart })
  const { start } = r

  const startedFor = useRef<string | null>(null)
  useEffect(() => {
    if (!wantStart || startedFor.current === caseId) return
    // A timer, so React's development double effect starts the run once, not twice; the ref
    // keeps later renders (before the URL loses ?start=1) from starting it again.
    const timer = setTimeout(() => {
      startedFor.current = caseId
      void start()
      // Drop ?start=1 so a refresh does not start the run again (it reconnects instead).
      router.replace(`/cases/${encodeURIComponent(caseId)}`, { scroll: false })
    }, 0)
    return () => clearTimeout(timer)
  }, [wantStart, start, router, caseId])

  const active = r.mode === "streaming" || r.mode === "following"
  const steps = buildTimeline({
    detail: r.detail,
    live: r.live,
    liveBase: r.liveBase,
    active,
    atGate: r.atGate,
  })
  const done = steps.filter((s) => s.state === "done" && s.node !== "await_approval")
  const running = steps.find((s) => s.state === "running")
  const guards = r.detail?.guards

  const announcement =
    r.mode === "done"
      ? r.atGate
        ? "Preparation is done. The packet is ready for your review."
        : "Preparation is done."
      : done.length > 0
        ? announceStep(done[done.length - 1]!)
        : ""

  return (
    <>
      <PageHeader
        title={caseId}
        description={describe(r.mode, r.atGate)}
        actions={
          r.traceUrl ? (
            <Button asChild variant="outline">
              <a href={r.traceUrl} target="_blank" rel="noreferrer">
                View trace
                <ExternalLinkIcon aria-hidden data-icon="inline-end" />
                <span className="sr-only"> (opens in a new tab)</span>
              </a>
            </Button>
          ) : null
        }
      />

      {/* Only the newest change is spoken; the list itself is not live. */}
      <div aria-live="polite" className="sr-only">
        {announcement}
      </div>

      {r.reconnected && r.mode !== "done" ? (
        <Notice icon={RefreshCwIcon}>
          Reconnected. Preparation stopped part way, so it continues from{" "}
          {running ? `“${running.label}”` : "the last saved step"}.
        </Notice>
      ) : null}
      {r.mode === "following" ? (
        <Notice icon={InfoIcon}>
          This case is already being prepared in another window or request. Its progress shows here
          as each step is saved.
        </Notice>
      ) : null}

      <section aria-labelledby="steps-heading" className="rounded-lg border bg-card p-6">
        <div className="mb-5 flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="steps-heading" className="text-base font-semibold">
            Preparation steps
          </h2>
          {done.length > 0 ? (
            <p className="text-sm text-muted-foreground tabular-nums">
              {done.length} {done.length === 1 ? "step" : "steps"} done
              {totalMs(done) ? ` in ${formatDuration(totalMs(done)!)}` : ""}
            </p>
          ) : null}
        </div>

        {r.mode === "checking" ? (
          <div className="flex flex-col gap-4" aria-busy="true" aria-label="Checking the run">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-10 w-full" />
            ))}
          </div>
        ) : (
          <StepList steps={steps} />
        )}

        {r.mode === "stopped" && r.run.error ? (
          <div
            role="alert"
            className="mt-5 flex flex-col gap-3 rounded-lg border border-destructive/30 bg-destructive-muted px-3 py-3 text-sm"
          >
            <p className="flex gap-2">
              <CircleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
              <span>
                {r.run.error.code === "run_in_progress"
                  ? "Preparation stopped before the end. Start again to continue from the last saved step."
                  : r.run.error.message}
              </span>
            </p>
            <div>
              <Button type="button" variant="outline" onClick={() => void start()}>
                Start again
              </Button>
            </div>
          </div>
        ) : null}

        {r.mode === "done" ? (
          <p className="mt-5 flex items-center gap-2 text-sm">
            <CircleCheckIcon aria-hidden className="size-4 text-success" />
            {r.atGate
              ? "The packet is ready for your review. Opening the review…"
              : "This case is finished."}
          </p>
        ) : null}

        {r.mode === "idle" ? (
          <div className="mt-5 flex flex-col items-start gap-3">
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <CircleDashedIcon aria-hidden className="size-4" />
              Preparation has not started.
            </p>
            <Button type="button" onClick={() => void start()}>
              <PlayIcon aria-hidden data-icon="inline-start" />
              Start preparation
            </Button>
          </div>
        ) : null}
      </section>

      <div className="mt-4 flex flex-col gap-3 text-sm sm:flex-row sm:items-center sm:justify-between">
        <p className="text-muted-foreground">
          You can leave this page. We will keep working.{" "}
          <Link
            href="/"
            className="font-medium text-primary underline-offset-4 outline-none hover:underline focus-visible:ring-3 focus-visible:ring-ring/50"
          >
            Back to cases
          </Link>
        </p>
        {guards ? <TokenCounter used={guards.tokens_used} max={guards.max_tokens} /> : null}
      </div>
    </>
  )
}

function describe(mode: RunMode, atGate: boolean): string {
  switch (mode) {
    case "checking":
      return "Checking where preparation is…"
    case "streaming":
    case "following":
      return "Preparing"
    case "done":
      return atGate ? "Ready for your review" : "Finished"
    case "stopped":
      return "Stopped"
    default:
      return "Not started"
  }
}

function totalMs(steps: TimelineStep[]): number | null {
  const known = steps.filter((s) => s.durationMs != null)
  return known.length ? known.reduce((n, s) => n + s.durationMs!, 0) : null
}

/** The steps as segments on one line, the same device as PolicySpine's criteria. */
function StepList({ steps }: { steps: TimelineStep[] }) {
  return (
    <ol className="relative flex flex-col gap-1">
      <span aria-hidden className="absolute top-4 bottom-4 left-[27px] w-px bg-border" />
      {steps.map((step) => (
        <li
          key={step.key}
          data-state={step.state}
          className="relative grid grid-cols-[56px_1fr_auto] items-start gap-x-4 py-1.5"
        >
          <Marker state={step.state} />
          <span className="flex min-w-0 flex-col pt-1">
            <span className="flex flex-wrap items-baseline gap-x-1">
              <span
                className={cn(
                  "font-medium",
                  step.state === "pending" && "font-normal text-muted-foreground"
                )}
              >
                {step.label}
              </span>
              <span className="sr-only">
                {step.state === "done"
                  ? "(done)"
                  : step.state === "running"
                    ? "(in progress)"
                    : "(not yet)"}
              </span>
            </span>
            {step.summary ? (
              <span className="text-sm text-muted-foreground">{step.summary}</span>
            ) : null}
            {step.state === "running" ? (
              <span className="text-sm text-muted-foreground">Working…</span>
            ) : null}
          </span>
          <span className="pt-1 text-sm text-muted-foreground tabular-nums">
            {step.state === "done" && step.durationMs != null
              ? formatDuration(step.durationMs)
              : null}
          </span>
        </li>
      ))}
    </ol>
  )
}

function Marker({ state }: { state: TimelineStep["state"] }) {
  return (
    <span
      aria-hidden
      className={cn(
        "z-10 flex h-7 w-14 items-center justify-center rounded-md border bg-card",
        state === "done" && "border-success/40 bg-success-muted",
        state === "running" && "border-primary/50 bg-accent",
        state === "pending" && "border-dashed border-border"
      )}
    >
      {state === "done" ? (
        <CircleCheckIcon className="size-4 text-success" />
      ) : state === "running" ? (
        <LoaderCircleIcon className="size-4 animate-spin text-primary motion-reduce:animate-none" />
      ) : (
        <CircleDashedIcon className="size-4 text-muted-foreground" />
      )}
    </span>
  )
}

function Notice({ icon: Icon, children }: { icon: typeof InfoIcon; children: ReactNode }) {
  return (
    <p
      role="status"
      className="mb-4 flex gap-2 rounded-lg border border-info/30 bg-info-muted px-3 py-3 text-sm"
    >
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0 text-info" />
      <span>{children}</span>
    </p>
  )
}

function TokenCounter({ used, max }: { used: number; max: number }) {
  const share = max > 0 ? Math.min(1, used / max) : 0
  return (
    <p className="flex items-center gap-3 text-muted-foreground">
      <span className="whitespace-nowrap tabular-nums">
        Tokens used: {numberFormat.format(used)} / {numberFormat.format(max)}
      </span>
      <span aria-hidden className="h-1.5 w-24 overflow-hidden rounded-full bg-muted">
        <span
          className={cn("block h-full rounded-full", share > 0.9 ? "bg-warning" : "bg-primary")}
          style={{ width: `${Math.max(share * 100, used > 0 ? 2 : 0)}%` }}
        />
      </span>
    </p>
  )
}
