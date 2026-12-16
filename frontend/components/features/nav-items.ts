import { CircleHelpIcon, FilePlus2Icon, GaugeIcon, ListChecksIcon } from "lucide-react"
import type { LucideIcon } from "lucide-react"

export type NavItem = { href: string; label: string; icon: LucideIcon }

export const NAV_ITEMS: readonly NavItem[] = [
  { href: "/", label: "Cases", icon: ListChecksIcon },
  { href: "/cases/new", label: "New case", icon: FilePlus2Icon },
  { href: "/evaluation", label: "Evaluation", icon: GaugeIcon },
  { href: "/help", label: "Help", icon: CircleHelpIcon },
]

/** "/" is active only on the case list and case pages; the rest by prefix. */
export function isActive(pathname: string, href: string): boolean {
  if (href === "/")
    return pathname === "/" || (pathname.startsWith("/cases/") && pathname !== "/cases/new")
  return pathname === href || pathname.startsWith(`${href}/`)
}
