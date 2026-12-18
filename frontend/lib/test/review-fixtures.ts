import type { CaseDetail } from "@/lib/api/client"

/**
 * A synthetic case at the review step, shaped like GET /cases/{id} (wireframe 4's case_026).
 * Used by the Vitest suites and e2e/case-review.spec.ts. No real data.
 */
export const REVIEW_CASE: CaseDetail = {
  case_id: "case_026",
  as_of: "2026-12-01",
  status: "awaiting_approval",
  current_step: "await_approval",
  waiting_for_approval: true,
  packet_saved: false,
  reviewer_account_closed: false,
  run_id: "run-1",
  trace_url: null,
  updated_at: "2026-12-16T10:00:00Z",
  errors: [],
  facts: [],
  steps: [],
  reviewer_chat: [],
  guards: null,
  approval: { decision: "pending" },
  documents: [
    {
      id: 1,
      name: "d1.pdf",
      original_name: "order.pdf",
      content_type: "application/pdf",
      size: 41200,
      page_count: 1,
    },
    {
      id: 2,
      name: "d2.jpg",
      original_name: "card.jpg",
      content_type: "image/jpeg",
      size: 120000,
      is_scan: true,
    },
    {
      id: 3,
      name: "d3.pdf",
      original_name: "clinic_note.pdf",
      content_type: "application/pdf",
      size: 52000,
    },
  ],
  packet: {
    route: "expedited",
    letter_text: "",
    claims: [],
    qa: { attempt: 1, passed: true, issues: [] },
  },
  readiness: {
    route: "expedited",
    criteria: [
      {
        criterion: "C1",
        status: "met",
        rationale: "Coverage is active on the request date.",
        evidence: [{ file: "d2.jpg", page: 1, line: 4, quote: "Coverage: active" }],
        policy_clauses: ["C1.1"],
      },
      {
        criterion: "C2",
        status: "met",
        rationale: "The order names the procedure, CPT code, ordering provider and date.",
        evidence: [{ file: "d1.pdf", page: 1, line: 2, quote: "Order date: 2026-11-20" }],
        policy_clauses: ["C2.1", "C2.2"],
      },
      {
        criterion: "C3",
        status: "met",
        rationale: "Diagnosis M51.16 is on the qualifying list.",
        evidence: [
          {
            file: "d1.pdf",
            page: 1,
            line: 7,
            quote: "Dx: M51.16 Intervertebral disc disorder w/ radiculopathy",
          },
        ],
        policy_clauses: ["C3.1"],
      },
      {
        criterion: "C4",
        status: "exception_applies",
        rationale: "Six weeks of care are not documented; the red-flag exception applies.",
        conflicts: ["Therapy start date differs: 2026-10-02 (note) and 2026-10-09 (order)."],
        evidence: [{ file: "d3.pdf", page: 1, line: 12 }],
        policy_clauses: ["C4.1", "C4.4"],
      },
      {
        criterion: "C5",
        status: "met",
        rationale: "Progressive neurological deficit is documented.",
        evidence: [{ file: "d3.pdf", page: 1, line: 15, quote: "New foot drop, left" }],
        policy_clauses: ["C5.2"],
      },
      {
        criterion: "C6",
        status: "unknown",
        rationale: "No imaging history was found in the documents.",
        policy_clauses: ["C6.1"],
      },
      {
        criterion: "C7",
        status: "met",
        rationale: "All required documents are present.",
        policy_clauses: ["C7.1"],
      },
    ],
    missing_documents: [],
    risk: {
      label: "medium",
      probability: 0.48,
      model_name: "xgboost-v1",
      top_factors: [
        { feature: "all_docs_present", contribution: -0.15 },
        { feature: "c6_unknown", contribution: 0.21 },
        { feature: "n_facts", contribution: 0.02 },
        { feature: "n_scanned", contribution: 0.09 },
      ],
    },
  },
}
