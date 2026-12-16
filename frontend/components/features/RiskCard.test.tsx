import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { RiskCard, topFactors, type RiskScore } from "@/components/features/RiskCard"
import { seriousAxeViolations } from "@/lib/test/axe"
import { REVIEW_CASE } from "@/lib/test/review-fixtures"

const RISK = REVIEW_CASE.readiness!.risk!

describe("RiskCard", () => {
  it("shows the score and the level as icon and text", () => {
    render(<RiskCard risk={RISK} />)
    expect(screen.getByText("0.48")).toBeInTheDocument()
    const level = screen.getByText("Medium", { selector: "[data-level]" })
    expect(level.querySelector("svg")).not.toBeNull()
  })

  it.each([
    ["low", 0.12, "Low"],
    ["medium", 0.48, "Medium"],
    ["high", 0.81, "High"],
  ])("shows the %s level", (label, probability, text) => {
    render(<RiskCard risk={{ label, probability, model_name: "m" }} />)
    expect(screen.getByText(text, { selector: "[data-level]" })).toBeInTheDocument()
  })

  it("falls back to the thresholds for an unexpected label", () => {
    render(<RiskCard risk={{ label: "?", probability: 0.7, model_name: "m" }} />)
    expect(screen.getByText("High", { selector: "[data-level]" })).toBeInTheDocument()
  })

  it("lists the top 3 factors by size with their direction", () => {
    render(<RiskCard risk={RISK} />)
    const items = screen.getAllByRole("listitem")
    expect(items).toHaveLength(3)
    expect(items.map((li) => li.dataset.direction)).toEqual(["up", "down", "up"])
    expect(items[0]).toHaveTextContent("C6 unknown, raises risk by +0.21")
    expect(items[1]).toHaveTextContent("All docs present, lowers risk by −0.15")
    expect(items[2]).toHaveTextContent("Scanned documents, raises risk by +0.09")
    for (const li of items) expect(li.querySelector("svg")).not.toBeNull()
  })

  it("explains a missing score", () => {
    render(<RiskCard risk={null} />)
    expect(screen.getByText(/Not scored/)).toBeInTheDocument()
  })

  it("has no serious axe violations", async () => {
    const { container } = render(<RiskCard risk={RISK} />)
    expect(await seriousAxeViolations(container)).toEqual([])
  })
})

describe("topFactors", () => {
  it("skips zero contributions and keeps n", () => {
    const factors: RiskScore["top_factors"] = [
      { feature: "a", contribution: 0 },
      { feature: "b", contribution: -0.5 },
      { feature: "c", contribution: 0.1 },
    ]
    expect(topFactors(factors, 1).map((f) => f.feature)).toEqual(["b"])
    expect(topFactors(factors).map((f) => f.feature)).toEqual(["b", "c"])
    expect(topFactors(undefined)).toEqual([])
  })
})
