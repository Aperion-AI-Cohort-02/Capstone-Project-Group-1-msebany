"use client"

import { useQuery } from "@tanstack/react-query"

import { api, unwrap, type Schemas } from "@/lib/api/client"

export type EvaluationSummary = Schemas["EvaluationSummary"]
export type EvaluationMetric = Schemas["EvaluationMetric"]
export type MetricStatus = EvaluationMetric["status"]
export type ComparisonRow = Schemas["ComparisonRow"]
export type RouteMiss = Schemas["RouteMiss"]

export const evaluationKeys = { summary: ["evaluation", "summary"] as const }

/** GET /evaluation/summary: graded proposal metrics, rules vs rules + Gemini, route misses.
 * The reports only change when an evaluation is re-run, so they are not refetched on focus. */
export function useEvaluationSummary() {
  return useQuery({
    queryKey: evaluationKeys.summary,
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
    queryFn: async ({ signal }) => unwrap(await api.GET("/evaluation/summary", { signal })),
  })
}
