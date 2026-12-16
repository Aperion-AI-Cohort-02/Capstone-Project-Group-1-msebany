"use client"

import { ExternalLinkIcon, GaugeIcon, RefreshCwIcon } from "lucide-react"

import { EmptyState } from "@/components/features/EmptyState"
import { MetricCard } from "@/components/features/MetricCard"
import { RouteMissTable } from "@/components/features/RouteMissTable"
import { RulesVsGeminiChart } from "@/components/features/RulesVsGeminiChart"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { useEvaluationSummary } from "@/hooks/use-evaluation"

const LANGSMITH_HOME = "https://smith.langchain.com"

function LangSmithLink({ url }: { url: string | null | undefined }) {
  const external = { target: "_blank", rel: "noopener noreferrer" } as const
  if (url) {
    return (
      <Button asChild variant="outline">
        <a href={url} {...external}>
          LangSmith experiment comparison
          <ExternalLinkIcon aria-hidden data-icon="inline-end" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      </Button>
    )
  }
  return (
    <p className="text-sm text-muted-foreground">
      Comparison link not configured (LANGSMITH_COMPARE_URL).{" "}
      <a
        href={LANGSMITH_HOME}
        {...external}
        className="font-medium text-primary underline underline-offset-4"
      >
        Open LangSmith<span className="sr-only"> (opens in a new tab)</span>
      </a>
    </p>
  )
}

function Loading() {
  return (
    <div aria-busy="true" aria-label="Loading evaluation results" className="flex flex-col gap-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-36" />
        ))}
      </div>
      <Skeleton className="h-80" />
    </div>
  )
}

/** The Evaluation page body: graded metric cards, rules vs rules + Gemini, route misses. */
export function EvaluationView() {
  const { data, isPending, isError, refetch, isFetching } = useEvaluationSummary()

  if (isPending) return <Loading />
  if (isError) {
    return (
      <EmptyState icon={GaugeIcon} title="Evaluation results could not be loaded">
        <span className="flex flex-col items-center gap-3">
          The API did not answer. Check that it is running, then try again.
          <Button variant="outline" onClick={() => void refetch()} disabled={isFetching}>
            <RefreshCwIcon aria-hidden />
            Try again
          </Button>
        </span>
      </EmptyState>
    )
  }
  const measured = data.metrics.some((m) => m.status !== "not_measured")
  if (!measured) {
    return (
      <EmptyState icon={GaugeIcon} title="No evaluation results to show">
        Results appear here once the dev-split evaluation has run and its reports are in reports/.
      </EmptyState>
    )
  }

  const met = data.metrics.filter((m) => m.status === "met").length
  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="metrics-heading" className="flex flex-col gap-3">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="metrics-heading" className="text-lg font-semibold">
            Proposal metrics
          </h2>
          <p className="text-sm text-muted-foreground">
            {met} of {data.metrics.length} targets met
          </p>
        </div>
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {data.metrics.map((m) => (
            <li key={m.key} className="grid">
              <MetricCard metric={m} />
            </li>
          ))}
        </ul>
      </section>

      <div className="grid gap-6 xl:grid-cols-5">
        <Card className="xl:col-span-3">
          <CardHeader>
            <CardTitle>
              <h2>Rules only vs rules + Gemini</h2>
            </CardTitle>
            <CardDescription>Intake accuracy by field group on the dev cases.</CardDescription>
          </CardHeader>
          <CardContent>
            {data.comparison.length ? (
              <RulesVsGeminiChart rows={data.comparison} />
            ) : (
              <p className="text-sm text-muted-foreground">No intake reports yet.</p>
            )}
          </CardContent>
        </Card>

        <Card className="xl:col-span-2">
          <CardHeader>
            <CardTitle>
              <h2>Route misses</h2>
            </CardTitle>
            <CardDescription>
              Dev cases where the prepared route differed from the reference. Open one to try it
              again.
            </CardDescription>
          </CardHeader>
          <CardContent className="flex flex-col gap-6">
            <RouteMissTable misses={data.route_misses} />
            <LangSmithLink url={data.langsmith_compare_url} />
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
