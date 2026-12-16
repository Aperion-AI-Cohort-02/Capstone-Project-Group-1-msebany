import { SearchIcon } from "lucide-react"

import { ThemeToggle } from "@/components/features/ThemeToggle"
import { UserMenu } from "@/components/features/UserMenu"
import { Input } from "@/components/ui/input"
import { SidebarTrigger } from "@/components/ui/sidebar"

export function TopBar({ userName }: { userName: string }) {
  return (
    <header className="sticky top-0 z-20 flex h-14 shrink-0 items-center gap-3 border-b bg-background/95 px-4 backdrop-blur supports-[backdrop-filter]:bg-background/80 md:px-6">
      <SidebarTrigger aria-label="Show or hide navigation" className="-ml-1" />
      <form role="search" action="/" className="relative w-full max-w-md">
        <label htmlFor="case-search" className="sr-only">
          Search cases
        </label>
        <SearchIcon
          aria-hidden
          className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
        />
        <Input
          id="case-search"
          name="q"
          type="search"
          placeholder="Search by case ID or member"
          autoComplete="off"
          className="h-9 pl-8"
        />
      </form>
      <div className="ml-auto flex items-center gap-1">
        <ThemeToggle />
        <UserMenu name={userName} />
      </div>
    </header>
  )
}
