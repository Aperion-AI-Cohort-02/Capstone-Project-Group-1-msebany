import type { LucideIcon } from "lucide-react"
import type { ReactNode } from "react"

/** An empty view says what is missing and offers the next step. */
export function EmptyState({
  icon: Icon,
  title,
  children,
  action,
}: {
  icon: LucideIcon
  title: string
  children: ReactNode
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-start gap-4 rounded-lg border border-dashed bg-card px-6 py-10 sm:items-center sm:text-center">
      <span className="flex size-10 items-center justify-center rounded-lg bg-accent text-accent-foreground">
        <Icon aria-hidden className="size-5" />
      </span>
      <div className="flex max-w-md flex-col gap-1">
        <h2 className="text-base font-semibold">{title}</h2>
        <div className="text-muted-foreground">{children}</div>
      </div>
      {action}
    </div>
  )
}
