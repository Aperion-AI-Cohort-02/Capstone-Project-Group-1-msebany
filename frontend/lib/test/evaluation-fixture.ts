import type { EvaluationSummary } from "@/hooks/use-evaluation"

/** A trimmed /evaluation/summary body with the committed dev numbers (reports/, 2026-12). */
export const EVALUATION_FIXTURE: EvaluationSummary = {
  reports: {},
  metrics: [
    {
      key: "key_field_extraction",
      metric: "Key-field extraction",
      target: "≥ 90%",
      target_value: 0.9,
      value: 0.9517,
      display: "95.2%",
      status: "met",
      note: "Rules only; rules + Gemini 96.1%",
      source: "intake_dev_rules.fact_accuracy",
    },
    {
      key: "route_accuracy",
      metric: "Route accuracy",
      target: "≥ 90%",
      target_value: 0.9,
      value: 0.8,
      display: "80.0%",
      status: "not_met",
      note: "3 route misses, listed below.",
      source: "e2e_dev_rules.route_accuracy",
    },
    {
      key: "near_example",
      metric: "Near example",
      target: "≥ 90%",
      target_value: 0.9,
      value: 0.88,
      display: "88.0%",
      status: "near",
      note: null,
      source: null,
    },
    {
      key: "policy_recall_at_3",
      metric: "Policy recall@3",
      target: "≥ 85%",
      target_value: 0.85,
      value: null,
      display: "—",
      status: "not_measured",
      note: "No report yet (reports/policy_recall.json)",
      source: null,
    },
  ],
  comparison: [
    { key: "fact_accuracy", metric: "Key fields", rules: 0.9517, rules_gemini: 0.9614 },
    { key: "route_agreement", metric: "Route", rules: 0.8, rules_gemini: 0.7333 },
  ],
  route_misses: [
    { case: "case_019", expected: "expedited", got: "request_documents" },
    { case: "case_036", expected: "standard", got: "request_documents" },
  ],
  langsmith_compare_url: null,
}
