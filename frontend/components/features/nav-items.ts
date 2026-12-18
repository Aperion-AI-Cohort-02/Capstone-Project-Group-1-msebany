import { CircleHelpIcon, FilePlus2Icon, GaugeIcon, ListChecksIcon, UsersIcon } from "lucide-react"
import type { LucideIcon } from "lucide-react"

import { can, type Permission } from "@/lib/auth/roles"

/** permission: shown only to roles that have it (a hint; the server refuses anyway). */
export type NavItem = { href: string; label: string; icon: LucideIcon; permission?: Permission }

export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/", label: "Cases", icon: ListChecksIcon },
  { href: "/cases/new", label: "New case", icon: FilePlus2Icon, permission: "cases:create" },
  { href: "/evaluation", label: "Evaluation", icon: GaugeIcon },
  { href: "/help", label: "Help", icon: CircleHelpIcon },
]

/** The Admin group: only admins see it (proxy.ts also sends others to /forbidden). The
 * audit log page joins it in ACC-14. */
export const ADMIN_NAV_ITEMS: readonly NavItem[] = [
  { href: "/admin/users", label: "Users", icon: UsersIcon, permission: "users:read" },
]

/** The items this role may use. */
export function visibleItems(items: readonly NavItem[], role: string | undefined): NavItem[] {
  return items.filter((item) => !item.permission || can(role, item.permission))
}

/** "/" is active only on the case list and case pages; the rest by prefix. */
export function isActive(pathname: string, href: string): boolean {
  if (href === "/")
    return pathname === "/" || (pathname.startsWith("/cases/") && pathname !== "/cases/new")
  return pathname === href || pathname.startsWith(`${href}/`)
}
