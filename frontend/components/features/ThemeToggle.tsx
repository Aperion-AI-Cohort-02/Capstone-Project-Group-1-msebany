"use client"

import { MoonIcon, SunIcon } from "lucide-react"
import { useTheme } from "next-themes"

import { Button } from "@/components/ui/button"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"

/** Switches between light and dark. Both icons render on the server; CSS shows the right
 * one, so there is no hydration mismatch or flash. */
export function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme()
  const next = resolvedTheme === "dark" ? "light" : "dark"

  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          aria-label="Switch color theme"
          onClick={() => setTheme(next)}
        >
          <SunIcon aria-hidden className="hidden dark:block" />
          <MoonIcon aria-hidden className="dark:hidden" />
        </Button>
      </TooltipTrigger>
      <TooltipContent>Light or dark mode</TooltipContent>
    </Tooltip>
  )
}
