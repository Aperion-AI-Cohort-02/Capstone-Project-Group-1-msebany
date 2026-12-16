import { cn } from "@/lib/utils"

/** Shown on every screen. */
export function AppFooter({ className }: { className?: string }) {
  return (
    <footer className={cn("text-xs text-muted-foreground", className)}>
      <p>Synthetic data only · Administrative support only</p>
    </footer>
  )
}
