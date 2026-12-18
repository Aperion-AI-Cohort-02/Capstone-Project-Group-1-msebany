import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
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

  it("links to My account", async () => {
    render(<UserMenu name="A. Reviewer" />)
    await userEvent.click(screen.getByRole("button", { name: "Account: A. Reviewer" }))
    const item = await screen.findByRole("menuitem", { name: "My account" })
    expect(item).toHaveAttribute("href", "/account")
  })
})
