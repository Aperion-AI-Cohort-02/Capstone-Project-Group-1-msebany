import { render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import { UserMenu } from "@/components/features/UserMenu"

vi.mock("@/app/(app)/actions", () => ({ signOutAction: vi.fn() }))

describe("UserMenu", () => {
  it("is named by its text, so the name contains what is visible (WCAG 2.5.3)", () => {
    render(<UserMenu name="e2e-reviewer" />)
    const button = screen.getByRole("button", { name: "Account: e2e-reviewer" })
    expect(button).not.toHaveAttribute("aria-label")
    expect(button.querySelector('[data-slot="avatar"]')).toHaveAttribute("aria-hidden", "true")
  })
})
