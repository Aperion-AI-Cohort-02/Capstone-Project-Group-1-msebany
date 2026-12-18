import { BanIcon, CircleCheckIcon, LockIcon, MailIcon, UserXIcon } from "lucide-react"
import type { LucideIcon } from "lucide-react"

import type { UserStatus } from "@/lib/api/client"
import { USER_STATUS_LABELS } from "@/lib/admin-users"
import { cn } from "@/lib/utils"

type Look = { icon: LucideIcon; chip: string; iconColor: string }

/** Color + icon + words for an account's status (never color alone). */
const LOOK: Record<UserStatus, Look> = {
  active: {
    icon: CircleCheckIcon,
    chip: "bg-success-muted border-success/30",
    iconColor: "text-success",
  },
  invited: { icon: MailIcon, chip: "bg-info-muted border-info/30", iconColor: "text-info" },
  disabled: {
    icon: BanIcon,
    chip: "bg-warning-muted border-warning/40",
    iconColor: "text-warning",
  },
  deleted: { icon: UserXIcon, chip: "bg-muted border-border", iconColor: "text-muted-foreground" },
}

const CHIP =
  "inline-flex h-6 shrink-0 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap text-foreground"

export function UserStatusChip({ status }: { status: UserStatus }) {
  const look = LOOK[status]
  const Icon = look.icon
  return (
    <span data-status={status} className={cn(CHIP, look.chip)}>
      <Icon aria-hidden className={cn("size-3.5", look.iconColor)} />
      {USER_STATUS_LABELS[status]}
    </span>
  )
}

/** Shown next to the status while sign-in is refused after too many failed attempts. */
export function LockedChip() {
  return (
    <span className={cn(CHIP, "border-destructive/30 bg-destructive-muted")}>
      <LockIcon aria-hidden className="size-3.5 text-destructive" />
      Locked
    </span>
  )
}
