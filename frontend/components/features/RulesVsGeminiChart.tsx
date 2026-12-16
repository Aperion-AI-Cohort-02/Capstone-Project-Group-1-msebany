"use client"

import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts"

import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart"
import type { ComparisonRow } from "@/hooks/use-evaluation"

const config = {
  rules: { label: "Rules only", color: "var(--chart-1)" },
  rules_gemini: { label: "Rules + Gemini", color: "var(--chart-2)" },
} satisfies ChartConfig

const pct = (v: number | null | undefined) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`)

/**
 * Intake on the dev cases, rules only vs rules + Gemini (grouped bars, 0–100%). The chart is
 * hidden from screen readers and keyboard (no Recharts accessibility layer); the same numbers
 * follow in a visually hidden table.
 */
export function RulesVsGeminiChart({ rows }: { rows: ComparisonRow[] }) {
  const data = rows.map((r) => ({
    metric: r.metric,
    rules: r.rules == null ? null : r.rules * 100,
    rules_gemini: r.rules_gemini == null ? null : r.rules_gemini * 100,
  }))
  return (
    <figure className="flex flex-col gap-2">
      <ChartContainer config={config} className="aspect-auto h-72 w-full" aria-hidden>
        <BarChart
          data={data}
          margin={{ top: 8, right: 8, left: 0, bottom: 0 }}
          accessibilityLayer={false}
        >
          <CartesianGrid vertical={false} />
          <XAxis dataKey="metric" tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis
            domain={[0, 100]}
            ticks={[0, 25, 50, 75, 100]}
            tickFormatter={(v: number) => `${v}%`}
            tickLine={false}
            axisLine={false}
            width={44}
          />
          <ChartTooltip
            cursor={false}
            content={
              <ChartTooltipContent
                formatter={(value, name) => (
                  <span className="flex w-full justify-between gap-3">
                    <span className="text-muted-foreground">
                      {config[name as keyof typeof config]?.label ?? name}
                    </span>
                    <span className="font-mono font-medium tabular-nums">
                      {`${Number(value).toFixed(1)}%`}
                    </span>
                  </span>
                )}
              />
            }
          />
          <ChartLegend content={<ChartLegendContent />} />
          <Bar dataKey="rules" fill="var(--color-rules)" radius={[4, 4, 0, 0]} />
          <Bar dataKey="rules_gemini" fill="var(--color-rules_gemini)" radius={[4, 4, 0, 0]} />
        </BarChart>
      </ChartContainer>
      <figcaption className="text-xs text-muted-foreground">
        Share of reference answers matched on the 15 development cases.
      </figcaption>
      <table className="sr-only">
        <caption>Intake accuracy, rules only vs rules + Gemini</caption>
        <thead>
          <tr>
            <th scope="col">Metric</th>
            <th scope="col">Rules only</th>
            <th scope="col">Rules + Gemini</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.key}>
              <th scope="row">{r.metric}</th>
              <td>{pct(r.rules)}</td>
              <td>{pct(r.rules_gemini)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  )
}
