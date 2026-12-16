import { cn } from "@/lib/utils"

/** Product mark: three stacked segments (a spine, and a checklist). */
export function BrandMark({ className }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={cn(
        "inline-flex size-8 shrink-0 flex-col items-center justify-center gap-[3px] rounded-lg bg-primary",
        className
      )}
    >
      <span className="h-[3px] w-3 rounded-full bg-primary-foreground/70" />
      <span className="h-[3px] w-4 rounded-full bg-primary-foreground" />
      <span className="h-[3px] w-3 rounded-full bg-primary-foreground/70" />
    </span>
  )
}
