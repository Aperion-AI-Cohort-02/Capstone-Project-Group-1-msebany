import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  CircleXIcon,
  ClipboardCheckIcon,
  LoaderCircleIcon,
  PencilLineIcon,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"

import { CASE_STATUS_LABELS, type CaseStatus } from "@/lib/case-list"
import { cn } from "@/lib/utils"

type Look = { icon: LucideIcon; chip: string; iconColor: string }

/** Color + icon + words for a case's status (never color alone). */
const LOOK: Record<CaseStatus, Look> = {
  awaiting_approval: {
    icon: ClipboardCheckIcon,
    chip: "bg-info-muted border-info/30",
    iconColor: "text-info",
  },
  running: {
    icon: LoaderCircleIcon,
    chip: "bg-accent border-primary/25",
    iconColor: "text-primary",
  },
  new: {
    icon: CircleDashedIcon,
    chip: "bg-muted border-border",
    iconColor: "text-muted-foreground",
  },
  saved: {
    icon: CircleCheckIcon,
    chip: "bg-success-muted border-success/30",
    iconColor: "text-success",
  },
  changes_requested: {
    icon: PencilLineIcon,
    chip: "bg-warning-muted border-warning/40",
    iconColor: "text-warning",
  },
  rejected: {
    icon: CircleXIcon,
    chip: "bg-destructive-muted border-destructive/30",
    iconColor: "text-destructive",
  },
  finished: {
    icon: CircleCheckIcon,
    chip: "bg-muted border-border",
    iconColor: "text-muted-foreground",
  },
  error: {
    icon: CircleAlertIcon,
    chip: "bg-destructive-muted border-destructive/30",
    iconColor: "text-destructive",
  },
}

export function CaseStatusChip({ status }: { status: string }) {
  const known = status in LOOK ? (status as CaseStatus) : null
  const look = known ? LOOK[known] : LOOK.new
  const Icon = look.icon
  return (
    <span
      data-status={status}
      className={cn(
        "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap text-foreground",
        look.chip
      )}
    >
      <Icon aria-hidden className={cn("size-3.5", look.iconColor)} />
      {known ? CASE_STATUS_LABELS[known] : status.replace(/_/g, " ")}
    </span>
  )
}
