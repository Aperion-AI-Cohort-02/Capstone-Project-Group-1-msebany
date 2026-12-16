import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it } from "vitest"

import { ThemeProvider } from "@/components/features/ThemeProvider"
import { ThemeToggle } from "@/components/features/ThemeToggle"
import { TooltipProvider } from "@/components/ui/tooltip"

function renderToggle() {
  return render(
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem={false}>
      <TooltipProvider>
        <ThemeToggle />
      </TooltipProvider>
    </ThemeProvider>
  )
}

describe("ThemeToggle", () => {
  it("has an accessible name", () => {
    renderToggle()
    expect(screen.getByRole("button", { name: "Switch color theme" })).toBeInTheDocument()
  })

  it("switches the page between light and dark", async () => {
    const user = userEvent.setup()
    renderToggle()
    const html = document.documentElement
    await waitFor(() => expect(html).toHaveClass("light"))

    await user.click(screen.getByRole("button", { name: "Switch color theme" }))
    await waitFor(() => expect(html).toHaveClass("dark"))

    await user.click(screen.getByRole("button", { name: "Switch color theme" }))
    await waitFor(() => expect(html).toHaveClass("light"))
  })
})
