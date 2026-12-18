import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { AppFooter } from "@/components/features/AppFooter"
import { AppSidebar } from "@/components/features/AppSidebar"
import { isActive } from "@/components/features/nav-items"
import { SessionRoleProvider } from "@/components/features/SessionRoleProvider"
import { initials } from "@/lib/initials"
import { SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar"
import { TooltipProvider } from "@/components/ui/tooltip"

const pathname = vi.hoisted(() => ({ value: "/" }))
vi.mock("next/navigation", () => ({ usePathname: () => pathname.value }))

function renderSidebar(role = "reviewer") {
  return render(
    <SessionRoleProvider person={{ username: `${role}1`, role }}>
      <TooltipProvider>
        <SidebarProvider defaultOpen>
          <AppSidebar />
          <SidebarTrigger aria-label="Show or hide navigation" />
        </SidebarProvider>
      </TooltipProvider>
    </SessionRoleProvider>
  )
}

describe("AppSidebar", () => {
  beforeEach(() => {
    pathname.value = "/"
  })

  it("links to Cases, New case, Evaluation and Help", () => {
    renderSidebar()
    const nav = screen.getByRole("navigation", { name: "Main navigation" })
    const links = within(nav).getAllByRole("link")
    expect(links.map((link) => [link.textContent, link.getAttribute("href")])).toEqual([
      ["Cases", "/"],
      ["New case", "/cases/new"],
      ["Evaluation", "/evaluation"],
      ["Help", "/help"],
    ])
  })

  it("hides the Admin group from a reviewer", () => {
    renderSidebar("reviewer")
    expect(screen.queryByRole("navigation", { name: "Admin" })).not.toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Users" })).not.toBeInTheDocument()
    expect(screen.queryByRole("link", { name: "Audit log" })).not.toBeInTheDocument()
  })

  it("shows the Admin group with Users and the audit log to an admin", () => {
    renderSidebar("admin")
    const admin = screen.getByRole("navigation", { name: "Admin" })
    expect(within(admin).getByRole("link", { name: "Users" })).toHaveAttribute(
      "href",
      "/admin/users"
    )
    expect(within(admin).getByRole("link", { name: "Audit log" })).toHaveAttribute(
      "href",
      "/admin/audit"
    )
  })

  it("hides New case from a viewer", () => {
    renderSidebar("viewer")
    const nav = screen.getByRole("navigation", { name: "Main navigation" })
    expect(
      within(nav)
        .getAllByRole("link")
        .map((link) => link.textContent)
    ).toEqual(["Cases", "Evaluation", "Help"])
    expect(screen.queryByRole("navigation", { name: "Admin" })).not.toBeInTheDocument()
  })

  it("marks the current page", () => {
    pathname.value = "/evaluation"
    renderSidebar()
    expect(screen.getByRole("link", { name: "Evaluation" })).toHaveAttribute("aria-current", "page")
    expect(screen.getByRole("link", { name: "Cases" })).not.toHaveAttribute("aria-current")
  })

  it("collapses to an icon rail and expands again", async () => {
    const user = userEvent.setup()
    const { container } = renderSidebar()
    const sidebar = () => container.querySelector('[data-slot="sidebar"]')
    expect(sidebar()).toHaveAttribute("data-state", "expanded")

    await user.click(screen.getByRole("button", { name: "Show or hide navigation" }))
    expect(sidebar()).toHaveAttribute("data-state", "collapsed")
    expect(sidebar()).toHaveAttribute("data-collapsible", "icon")

    await user.click(screen.getByRole("button", { name: "Show or hide navigation" }))
    expect(sidebar()).toHaveAttribute("data-state", "expanded")
  })
})

describe("isActive", () => {
  it("keeps Cases active on a case page but not on New case", () => {
    expect(isActive("/cases/case_001", "/")).toBe(true)
    expect(isActive("/cases/new", "/")).toBe(false)
    expect(isActive("/cases/new", "/cases/new")).toBe(true)
    expect(isActive("/help", "/")).toBe(false)
  })
})

describe("AppFooter", () => {
  it("shows the data and scope note", () => {
    render(<AppFooter />)
    expect(
      screen.getByText("Synthetic data only · Administrative support only")
    ).toBeInTheDocument()
  })
})

describe("initials", () => {
  it("takes two letters from the reviewer name", () => {
    expect(initials("reviewer1")).toBe("RE")
    expect(initials("Dana Reviewer")).toBe("DR")
    expect(initials("dana.reviewer")).toBe("DR")
  })
})
