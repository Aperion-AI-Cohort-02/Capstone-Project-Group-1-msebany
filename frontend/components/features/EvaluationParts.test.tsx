import { render, screen, within } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { EVALUATION_FIXTURE } from "@/lib/test/evaluation-fixture"
import { seriousAxeViolations } from "@/lib/test/axe"

import { MetricCard } from "./MetricCard"
import { RouteMissTable, sampleCaseHref } from "./RouteMissTable"
import { RulesVsGeminiChart } from "./RulesVsGeminiChart"

const byKey = (key: string) => EVALUATION_FIXTURE.metrics.find((m) => m.key === key)!

describe("MetricCard", () => {
  it.each([
    ["key_field_extraction", "Met", "95.2%"],
    ["route_accuracy", "Not met", "80.0%"],
    ["near_example", "Close to target", "88.0%"],
  ])("%s shows value, target and its grade in words", (key, word, value) => {
    const { container } = render(<MetricCard metric={byKey(key)} />)
    expect(screen.getByText(value)).toBeInTheDocument()
    expect(screen.getByText("Target ≥ 90%")).toBeInTheDocument()
    const chip = screen.getByText(word)
    expect(chip.querySelector("svg") ?? chip.parentElement?.querySelector("svg")).not.toBeNull()
    expect(container.querySelector("[data-status]")?.textContent).toBe(word)
  })

  it("says when a metric has no report yet", () => {
    render(<MetricCard metric={byKey("policy_recall_at_3")} />)
    expect(screen.getByText("Not measured")).toBeInTheDocument()
    expect(screen.getByLabelText("No value")).toBeInTheDocument()
    expect(screen.getByText(/No report yet/)).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<MetricCard metric={byKey("route_accuracy")} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})

describe("RouteMissTable", () => {
  it("links each miss to the New case screen with the sample preselected", () => {
    render(<RouteMissTable misses={EVALUATION_FIXTURE.route_misses} />)
    const link = screen.getByRole("link", { name: /Open case_019 in New case/ })
    expect(link).toHaveAttribute("href", "/cases/new?sample=case_019")
    const row = link.closest("tr")!
    expect(within(row).getByText("Expedited")).toBeInTheDocument()
    expect(within(row).getByText("Request documents")).toBeInTheDocument()
  })

  it("encodes the case id", () => {
    expect(sampleCaseHref("a&b")).toBe("/cases/new?sample=a%26b")
  })

  it("says so when there are no misses", () => {
    render(<RouteMissTable misses={[]} />)
    expect(screen.getByText(/Every dev case got the expected route/)).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<RouteMissTable misses={EVALUATION_FIXTURE.route_misses} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})

describe("RulesVsGeminiChart", () => {
  it("gives screen readers the numbers as a table", () => {
    render(<RulesVsGeminiChart rows={EVALUATION_FIXTURE.comparison} />)
    const table = screen.getByRole("table", { name: /rules only vs rules \+ Gemini/ })
    const route = within(table).getByRole("rowheader", { name: "Route" }).closest("tr")!
    expect(within(route).getByText("80.0%")).toBeInTheDocument()
    expect(within(route).getByText("73.3%")).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<RulesVsGeminiChart rows={EVALUATION_FIXTURE.comparison} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})
