import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { NewCaseGate } from "@/components/features/NewCaseGate"
import { asRole } from "@/lib/test/session"

describe("NewCaseGate", () => {
  it("shows the form to a reviewer", () => {
    render(<NewCaseGate>form</NewCaseGate>, { wrapper: asRole("reviewer") })
    expect(screen.getByText("form")).toBeInTheDocument()
  })

  it("tells a viewer why there is no form", () => {
    render(<NewCaseGate>form</NewCaseGate>, { wrapper: asRole("viewer") })
    expect(screen.queryByText("form")).not.toBeInTheDocument()
    expect(
      screen.getByRole("heading", { name: "Your role cannot create cases" })
    ).toBeInTheDocument()
  })
})
