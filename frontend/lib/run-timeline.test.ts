import { describe, expect, it } from "vitest"

import type { CaseDetail } from "@/lib/api/client"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"
import {
  announceStep,
  buildTimeline,
  formatDuration,
  stepSummary,
  type TimelineStep,
} from "@/lib/run-timeline"

const t = (s: number) => new Date(Date.UTC(2026, 11, 16, 10, 0, s)).toISOString()

function detail(steps: [string, number][]): CaseDetail {
  return {
    ...REVIEW_CASE,
    status: "running",
    steps: steps.map(([step, sec], i) => ({ seq: i + 1, step, at: t(sec) })),
  }
}

const brief = (steps: TimelineStep[]) => steps.map((s) => [s.node, s.state, s.durationMs])

describe("buildTimeline", () => {
  it("shows saved steps with durations, hides the coordinator and marks the next step", () => {
    const steps = buildTimeline({
      detail: detail([
        ["coordinator", 1],
        ["intake_documents", 7],
        ["coordinator", 8],
      ]),
      live: [],
      liveBase: 0,
      active: true,
      atGate: false,
    })
    expect(brief(steps)).toEqual([
      ["intake_documents", "done", 6000],
      ["search_policy", "running", null],
      ["assess_readiness", "pending", null],
      ["draft_packet", "pending", null],
      ["qa_packet", "pending", null],
      ["await_approval", "pending", null],
    ])
  })

  it("adds live steps the refetched case does not list yet, with client timings", () => {
    const steps = buildTimeline({
      detail: detail([["coordinator", 1]]),
      live: [
        { node: "coordinator", durationMs: 900 },
        { node: "intake_documents", durationMs: 6100 },
      ],
      liveBase: 0,
      active: true,
      atGate: false,
    })
    // One saved step came from this run, so only the second live one is extra.
    expect(brief(steps).slice(0, 2)).toEqual([
      ["intake_documents", "done", 6100],
      ["search_policy", "running", null],
    ])
  })

  it("waits for the refetched case before summing up a step only the stream reported", () => {
    const input = {
      live: [
        { node: "coordinator", durationMs: 900 },
        { node: "intake_documents", durationMs: 6100 },
      ],
      liveBase: 0,
      active: true,
      atGate: false,
    }
    const before = buildTimeline({ ...input, detail: detail([["coordinator", 1]]) })
    expect(before[0]).toMatchObject({ node: "intake_documents", state: "done", summary: null })

    const after = buildTimeline({
      ...input,
      detail: detail([
        ["coordinator", 1],
        ["intake_documents", 7],
      ]),
    })
    expect(after[0]!.summary).toMatch(/files?, \d+ facts? found/)
  })

  it("counts live steps from the saved steps a continued run started with", () => {
    const steps = buildTimeline({
      detail: detail([
        ["coordinator", 1],
        ["intake_documents", 7],
      ]),
      live: [
        { node: "coordinator", durationMs: 500 },
        { node: "search_policy", durationMs: 1200 },
      ],
      liveBase: 2,
      active: true,
      atGate: false,
    })
    expect(steps.filter((s) => s.state === "done").map((s) => s.node)).toEqual([
      "intake_documents",
      "search_policy",
    ])
  })

  it("keeps a repeated step (a QA retry) and ends at the gate", () => {
    const steps = buildTimeline({
      detail: detail([
        ["draft_packet", 1],
        ["qa_packet", 2],
        ["draft_packet", 3],
        ["qa_packet", 4],
      ]),
      live: [],
      liveBase: 0,
      active: false,
      atGate: true,
    })
    const nodes = steps.map((s) => s.node)
    expect(nodes.filter((n) => n === "draft_packet")).toHaveLength(2)
    expect(new Set(steps.map((s) => s.key)).size).toBe(steps.length)
    expect(steps.at(-1)).toMatchObject({ node: "await_approval", state: "done" })
  })

  it("marks nothing running when no run is going on", () => {
    const steps = buildTimeline({
      detail: undefined,
      live: [],
      liveBase: 0,
      active: false,
      atGate: false,
    })
    expect(steps.every((s) => s.state === "pending")).toBe(true)
  })
})

describe("stepSummary", () => {
  it("says what each step produced in counts, never document text", () => {
    expect(stepSummary("intake_documents", REVIEW_CASE)).toMatch(/^\d+ files?, \d+ facts? found/)
    expect(stepSummary("assess_readiness", REVIEW_CASE)).toMatch(/\d+ met.*route Expedited/)
    expect(stepSummary("coordinator", REVIEW_CASE)).toBeNull()
    expect(stepSummary("intake_documents", undefined)).toBeNull()
  })
})

describe("formatDuration and announceStep", () => {
  it("formats short and long steps", () => {
    expect(formatDuration(40)).toBe("< 0.1 s")
    expect(formatDuration(6100)).toBe("6.1 s")
    expect(formatDuration(65_000)).toBe("1 min 5 s")
  })

  it("speaks the step's end in words", () => {
    const step: TimelineStep = {
      key: "k",
      node: "intake_documents",
      label: "Read documents",
      state: "done",
      durationMs: 6100,
      summary: null,
    }
    expect(announceStep(step)).toBe("Read documents finished in 6.1 seconds.")
    expect(announceStep({ ...step, durationMs: null })).toBe("Read documents finished.")
    expect(announceStep({ ...step, durationMs: 40 })).toBe(
      "Read documents finished in under 0.1 seconds."
    )
  })
})
