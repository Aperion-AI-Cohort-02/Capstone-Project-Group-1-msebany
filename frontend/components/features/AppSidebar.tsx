"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useEffect, useRef } from "react"

import { BrandMark } from "@/components/features/BrandMark"
import {
  ADMIN_NAV_ITEMS,
  NAV_ITEMS,
  isActive,
  visibleItems,
  type NavItem,
} from "@/components/features/nav-items"
import { useSessionPerson } from "@/components/features/SessionRoleProvider"
import {
  Sidebar,
  SidebarContent,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar"
import { useMediaQuery } from "@/hooks/use-mobile"

/** Below 1024 px the sidebar folds to an icon rail (below 768 px it is a drawer). */
function useCompactCollapse() {
  const compact = useMediaQuery("(max-width: 1023px)")
  const { setOpen } = useSidebar()
  const previous = useRef<boolean | null>(null)
  useEffect(() => {
    // Act only when the breakpoint changes (setOpen changes identity on every toggle).
    // On first render only fold: never force it open over the reviewer's saved choice.
    if (previous.current === compact) return
    const firstRender = previous.current === null
    previous.current = compact
    if (firstRender) {
      if (compact) setOpen(false)
      return
    }
    setOpen(!compact)
  }, [compact, setOpen])
}

function NavLinks({ items, pathname }: { items: readonly NavItem[]; pathname: string }) {
  const { isMobile, setOpenMobile } = useSidebar()
  return (
    <SidebarMenu>
      {items.map((item) => {
        const active = isActive(pathname, item.href)
        const Icon = item.icon
        return (
          <SidebarMenuItem key={item.href}>
            <SidebarMenuButton asChild isActive={active} tooltip={item.label}>
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                onClick={() => {
                  if (isMobile) setOpenMobile(false)
                }}
              >
                <Icon aria-hidden />
                <span>{item.label}</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        )
      })}
    </SidebarMenu>
  )
}

/** Links follow the signed-in role (SessionRoleProvider): New case is hidden from viewers,
 * the Admin group is shown to admins only. Hiding is a hint; the server refuses anyway. */
export function AppSidebar() {
  const pathname = usePathname()
  const role = useSessionPerson()?.role
  useCompactCollapse()
  const main = visibleItems(NAV_ITEMS, role)
  const admin = visibleItems(ADMIN_NAV_ITEMS, role)

  return (
    <Sidebar collapsible="icon" aria-label="Main">
      <SidebarHeader className="h-14 justify-center border-b border-sidebar-border">
        <Link
          href="/"
          className="flex items-center gap-2.5 rounded-md px-1 outline-none group-data-[collapsible=icon]:px-0 focus-visible:ring-2 focus-visible:ring-sidebar-ring"
        >
          <BrandMark className="size-7" />
          <span className="truncate text-sm font-semibold group-data-[collapsible=icon]:sr-only">
            PriorAuth Intelligence
          </span>
        </Link>
      </SidebarHeader>
      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent>
            <nav aria-label="Main navigation">
              <NavLinks items={main} pathname={pathname} />
            </nav>
          </SidebarGroupContent>
        </SidebarGroup>
        {admin.length > 0 ? (
          <SidebarGroup>
            <SidebarGroupLabel id="admin-nav-label">Admin</SidebarGroupLabel>
            <SidebarGroupContent>
              <nav aria-labelledby="admin-nav-label">
                <NavLinks items={admin} pathname={pathname} />
              </nav>
            </SidebarGroupContent>
          </SidebarGroup>
        ) : null}
      </SidebarContent>
      <SidebarRail aria-label="Collapse or expand navigation" />
    </Sidebar>
  )
}
