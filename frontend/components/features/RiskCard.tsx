import {
  CircleAlertIcon,
  CircleCheckIcon,
  CircleDashedIcon,
  TrendingDownIcon,
  TrendingUpIcon,
  TriangleAlertIcon,
} from "lucide-react"
import type { LucideIcon } from "lucide-react"

import type { components } from "@/lib/api/schema"
import { riskFactorLabel } from "@/lib/review-labels"
import { cn } from "@/lib/utils"

export type RiskScore = components["schemas"]["RiskScore"]
export type RiskFactor = components["schemas"]["RiskFactor"]
export type Level = "low" | "medium" | "high"

/** The model's label thresholds (src/priorauth/risk/model.py risk_label). */
const THRESHOLDS = [0.33, 0.66] as const

export const LEVEL_LOOK: Record<
  Level,
  { label: string; icon: LucideIcon; tone: string; fill: string }
> = {
  low: { label: "Low", icon: CircleCheckIcon, tone: "text-success", fill: "bg-success" },
  medium: { label: "Medium", icon: CircleAlertIcon, tone: "text-warning", fill: "bg-warning" },
  high: {
    label: "High",
    icon: TriangleAlertIcon,
    tone: "text-destructive",
    fill: "bg-destructive",
  },
}

function toLevel(risk: RiskScore): Level {
  const label = risk.label.toLowerCase()
  if (label === "low" || label === "medium" || label === "high") return label
  if (risk.probability < THRESHOLDS[0]) return "low"
  return risk.probability < THRESHOLDS[1] ? "medium" : "high"
}

/** The n factors that moved the score most, largest first (by absolute SHAP value). */
export function topFactors(factors: RiskFactor[] = [], n = 3): RiskFactor[] {
  return [...factors]
    .filter((f) => f.contribution !== 0)
    .sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))
    .slice(0, n)
}

const signed = (v: number) => `${v > 0 ? "+" : "−"}${Math.abs(v).toFixed(2)}`

/**
 * Return risk: the chance the payer sends the packet back, the level (icon + text) and the
 * three factors that moved it most, each with its direction as an arrow, a sign and words.
 * It is a model estimate to help prioritise, not a decision.
 */
export function RiskCard({ risk }: { risk: RiskScore | null | undefined }) {
  return (
    <section aria-labelledby="risk-heading" className="rounded-lg border bg-card p-4 sm:p-6">
      <h2 id="risk-heading" className="text-base font-semibold">
        Return risk
      </h2>
      {risk ? (
        <RiskBody risk={risk} />
      ) : (
        <p className="mt-3 flex items-center gap-2 text-sm text-muted-foreground">
          <CircleDashedIcon aria-hidden className="size-4" />
          Not scored. The risk model runs after the criteria are checked.
        </p>
      )}
    </section>
  )
}

function RiskBody({ risk }: { risk: RiskScore }) {
  const level = toLevel(risk)
  const look = LEVEL_LOOK[level]
  const Icon = look.icon
  const probability = Math.min(1, Math.max(0, risk.probability))
  const factors = topFactors(risk.top_factors)
  const scale = Math.max(...factors.map((f) => Math.abs(f.contribution)), 0.01)

  return (
    <>
      <div className="mt-3 flex items-end justify-between gap-4">
        <p className="flex items-center gap-2 text-lg font-medium" data-level={level}>
          <Icon aria-hidden className={cn("size-5", look.tone)} />
          {look.label}
        </p>
        <p className="text-3xl leading-none font-semibold tracking-tight tabular-nums">
          <span className="sr-only">Score </span>
          {probability.toFixed(2)}
        </p>
      </div>

      <div aria-hidden className="mt-3">
        <div className="relative h-1.5 rounded-full bg-muted">
          <div
            className={cn("absolute inset-y-0 left-0 rounded-full", look.fill)}
            style={{ width: `${probability * 100}%` }}
          />
          {THRESHOLDS.map((t) => (
            <span
              key={t}
              className="absolute -top-1 -bottom-1 w-px bg-foreground/30"
              style={{ left: `${t * 100}%` }}
            />
          ))}
        </div>
        <div className="mt-1 flex justify-between text-xs text-muted-foreground">
          <span>Low</span>
          <span>Medium</span>
          <span>High</span>
        </div>
      </div>

      {factors.length > 0 ? (
        <>
          <h3 className="mt-5 text-sm font-medium">What moved the score most</h3>
          <ul className="mt-2 flex flex-col gap-3">
            {factors.map((f) => {
              const up = f.contribution > 0
              const Arrow = up ? TrendingUpIcon : TrendingDownIcon
              return (
                <li
                  key={f.feature}
                  data-direction={up ? "up" : "down"}
                  className="grid grid-cols-[auto_1fr_auto] items-center gap-x-2 gap-y-1.5 text-sm"
                >
                  <Arrow
                    aria-hidden
                    className={cn("size-4", up ? "text-destructive" : "text-success")}
                  />
                  <span className="min-w-0">
                    {riskFactorLabel(f.feature)}
                    <span className="sr-only">
                      {up ? ", raises risk by " : ", lowers risk by "}
                    </span>
                  </span>
                  <span className="font-medium tabular-nums">{signed(f.contribution)}</span>
                  <span aria-hidden className="col-start-2 col-end-4 flex h-1">
                    <span className="flex flex-1 justify-end">
                      {!up ? (
                        <span
                          className="h-full rounded-l-full bg-success/70"
                          style={{ width: `${(Math.abs(f.contribution) / scale) * 100}%` }}
                        />
                      ) : null}
                    </span>
                    <span className="w-px bg-foreground/30" />
                    <span className="flex flex-1">
                      {up ? (
                        <span
                          className="h-full rounded-r-full bg-destructive/70"
                          style={{ width: `${(f.contribution / scale) * 100}%` }}
                        />
                      ) : null}
                    </span>
                  </span>
                </li>
              )
            })}
          </ul>
          <p className="mt-2 text-xs text-muted-foreground">
            Up arrows and + raise the risk; down arrows and − lower it.
          </p>
        </>
      ) : null}

      <p className="mt-4 text-xs text-muted-foreground">
        Estimate from {risk.model_name}, to help you prioritise. It is not a decision.
      </p>
    </>
  )
}
