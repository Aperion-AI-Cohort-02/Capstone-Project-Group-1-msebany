import type { CaseDetail } from "@/lib/api/client"
import { ROUTE_LABELS, type Route } from "@/lib/review-labels"

/**
 * The processing screen's step list (wireframe 3), built from two sources:
 * - the steps the server saved (CaseDetail.steps, each with its time), which survive a reload;
 * - the live step_finished events of a stream this window is reading, which arrive first.
 * A live step stops being "extra" once the refetched case lists it.
 */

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

/** The usual path to the approval gate; the coordinator may repeat a step (a QA retry). */
export const PIPELINE = [
  "intake_documents",
  "search_policy",
  "assess_readiness",
  "draft_packet",
  "qa_packet",
  "await_approval",
] as const

/** Steps that are plumbing, not progress a reviewer cares about. */
const HIDDEN = new Set(["coordinator", "finish", "save_packet"])

export type StepState = "done" | "running" | "pending"

export type TimelineStep = {
  key: string
  node: string
  label: string
  state: StepState
  durationMs: number | null
  summary: string | null
}

export type LiveStep = { node: string; durationMs: number | null }

type Input = {
  detail: CaseDetail | undefined
  /** step_finished events of this window's stream, with client-side durations. */
  live: LiveStep[]
  /** How many saved steps the case had when this window's stream started. */
  liveBase: number
  /** A run is going on (streamed here or followed). */
  active: boolean
  /** The run is waiting at the approval gate. */
  atGate: boolean
}

export function buildTimeline({ detail, live, liveBase, active, atGate }: Input): TimelineStep[] {
  const saved = detail?.steps ?? []
  const all: { node: string; durationMs: number | null; saved: boolean }[] = saved.map((s, i) => {
    const prev = saved[i - 1]
    const ms = prev ? Date.parse(s.at) - Date.parse(prev.at) : null
    return {
      node: s.step,
      durationMs: ms != null && Number.isFinite(ms) && ms >= 0 ? ms : null,
      saved: true,
    }
  })
  const fromThisRun = Math.max(0, saved.length - liveBase)
  all.push(...live.slice(fromThisRun).map((s) => ({ ...s, saved: false })))

  const done: TimelineStep[] = all
    .map((s, i) => ({ ...s, i }))
    .filter((s) => !HIDDEN.has(s.node) && s.node !== "await_approval")
    .map((s) => ({
      key: `${s.node}-${s.i}`,
      node: s.node,
      label: STEP_LABELS[s.node] ?? s.node,
      state: "done",
      durationMs: s.durationMs,
      // A step only the stream has reported: the case on hand predates it, so its counts
      // would be stale ("0 facts found"). Its summary shows once the refetch lists the step.
      summary: s.saved ? stepSummary(s.node, detail) : null,
    }))

  const seen = new Set(done.map((s) => s.node))
  const rest: TimelineStep[] = PIPELINE.filter((n) => !seen.has(n)).map((node) => ({
    key: node,
    node,
    label: STEP_LABELS[node]!,
    state: node === "await_approval" && atGate ? "done" : "pending",
    durationMs: null,
    summary: null,
  }))
  if (active) {
    const next = rest.find((s) => s.state === "pending")
    if (next) next.state = "running"
  }
  return [...done, ...rest]
}

function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`
}

/** One line on what a finished step produced; ids and counts only, never document text. */
export function stepSummary(node: string, detail: CaseDetail | undefined): string | null {
  if (!detail) return null
  switch (node) {
    case "intake_documents": {
      const documents = detail.documents ?? []
      const scans = documents.filter((d) => d.is_scan).length
      const parts = [
        plural(documents.length, "file"),
        `${plural(detail.facts?.length ?? 0, "fact")} found`,
      ]
      if (scans) parts.push(`${plural(scans, "scanned document")} read by OCR`)
      return parts.join(", ")
    }
    case "search_policy":
      return "CRHP-RAD-014 clauses for C1–C7"
    case "assess_readiness": {
      const r = detail.readiness
      if (!r) return null
      const count = (status: string) => r.criteria.filter((c) => c.status === status).length
      const parts = [
        [count("met"), "met"],
        [count("not_met"), "not met"],
        [count("exception_applies"), "exception applies"],
        [count("unknown"), "unknown"],
      ]
        .filter(([n]) => (n as number) > 0)
        .map(([n, word]) => `${n} ${word}`)
      const route = ROUTE_LABELS[r.route as Route] ?? r.route
      return [parts.join(", "), `route ${route}`].filter(Boolean).join("; ")
    }
    case "draft_packet": {
      const claims = detail.packet?.claims?.length
      return claims != null ? `${plural(claims, "cited claim")} in the letter` : null
    }
    case "qa_packet": {
      const qa = detail.packet?.qa
      if (!qa) return null
      return qa.passed ? "QA passed" : `QA found ${plural(qa.issues?.length ?? 0, "issue")}`
    }
    default:
      return null
  }
}

/** "6.1 s", "1 min 5 s"; under 0.1 s is "< 0.1 s". */
export function formatDuration(ms: number): string {
  if (ms < 100) return "< 0.1 s"
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)} s`
  const total = Math.round(ms / 1000)
  return `${Math.floor(total / 60)} min ${total % 60} s`
}

/** Spoken form for the live region: "Read documents finished in 6.1 seconds." */
export function announceStep(step: TimelineStep): string {
  const time = step.durationMs != null ? formatDuration(step.durationMs) : null
  const spoken = time
    ?.replace(/^< /, "under ")
    .replace(/ s$/, " seconds")
    .replace(" min ", " minutes ")
  return spoken ? `${step.label} finished in ${spoken}.` : `${step.label} finished.`
}
