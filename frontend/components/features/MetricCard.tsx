import { CircleAlertIcon, CircleCheckIcon, CircleDashedIcon, CircleXIcon } from "lucide-react"
import type { LucideIcon } from "lucide-react"

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import type { EvaluationMetric, MetricStatus } from "@/hooks/use-evaluation"
import { cn } from "@/lib/utils"

type Look = { label: string; icon: LucideIcon; chip: string; iconColor: string; edge: string }

/** Color + icon + word for every grade (never color alone); the grading is the backend's. */
export const METRIC_LOOK: Record<MetricStatus, Look> = {
  met: {
    label: "Met",
    icon: CircleCheckIcon,
    chip: "bg-success-muted border-success/30",
    iconColor: "text-success",
    edge: "border-l-success",
  },
  near: {
    label: "Close to target",
    icon: CircleAlertIcon,
    chip: "bg-warning-muted border-warning/40",
    iconColor: "text-warning",
    edge: "border-l-warning",
  },
  not_met: {
    label: "Not met",
    icon: CircleXIcon,
    chip: "bg-destructive-muted border-destructive/30",
    iconColor: "text-destructive",
    edge: "border-l-destructive",
  },
  not_measured: {
    label: "Not measured",
    icon: CircleDashedIcon,
    chip: "bg-muted border-border",
    iconColor: "text-muted-foreground",
    edge: "border-l-border",
  },
}

export function MetricStatusChip({ status }: { status: MetricStatus }) {
  const look = METRIC_LOOK[status]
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
      {look.label}
    </span>
  )
}

/** One proposal metric: value, target, grade and a short note on how it was measured. */
export function MetricCard({ metric }: { metric: EvaluationMetric }) {
  const measured = metric.value != null
  return (
    <Card
      data-metric={metric.key}
      className={cn("gap-3 border-l-4 py-4", METRIC_LOOK[metric.status].edge)}
    >
      <CardHeader className="px-4">
        <CardTitle className="text-sm leading-snug font-medium">
          <h3>{metric.metric}</h3>
        </CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-2 px-4">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
          <p
            className={cn(
              "text-2xl font-semibold tracking-tight tabular-nums",
              !measured && "text-muted-foreground"
            )}
          >
            {measured ? metric.display : <span aria-label="No value">—</span>}
          </p>
          <MetricStatusChip status={metric.status} />
        </div>
        <p className="text-xs text-muted-foreground">Target {metric.target}</p>
        {metric.note ? <p className="text-xs text-muted-foreground">{metric.note}</p> : null}
      </CardContent>
    </Card>
  )
}
