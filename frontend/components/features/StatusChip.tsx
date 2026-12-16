import {
  CircleCheckIcon,
  CircleHelpIcon,
  CircleMinusIcon,
  CircleXIcon,
  ShieldCheckIcon,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"

import type { components } from "@/lib/api/schema"
import { cn } from "@/lib/utils"

export type CriterionStatus = components["schemas"]["CriterionStatus"]

type Look = { label: string; icon: LucideIcon; chip: string; iconColor: string }

/** Color + icon + text for every criterion status (never color alone). */
export const STATUS_LOOK: Record<CriterionStatus, Look> = {
  met: {
    label: "Met",
    icon: CircleCheckIcon,
    chip: "bg-success-muted border-success/30",
    iconColor: "text-success",
  },
  not_met: {
    label: "Not met",
    icon: CircleXIcon,
    chip: "bg-destructive-muted border-destructive/30",
    iconColor: "text-destructive",
  },
  unknown: {
    label: "Unknown",
    icon: CircleHelpIcon,
    chip: "bg-warning-muted border-warning/40",
    iconColor: "text-warning",
  },
  exception_applies: {
    label: "Exception applies",
    icon: ShieldCheckIcon,
    chip: "bg-info-muted border-info/30",
    iconColor: "text-info",
  },
  not_applicable: {
    label: "Not applicable",
    icon: CircleMinusIcon,
    chip: "bg-muted border-border",
    iconColor: "text-muted-foreground",
  },
}

export function StatusChip({ status, className }: { status: CriterionStatus; className?: string }) {
  const look = STATUS_LOOK[status]
  const Icon = look.icon
  return (
    <span
      data-status={status}
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap text-foreground",
        look.chip,
        className
      )}
    >
      <Icon aria-hidden className={cn("size-3.5", look.iconColor)} />
      {look.label}
    </span>
  )
}
