/**
 * Sample cases offered on the New case screen ("Use a sample case"). The backend copies the
 * documents of data/cases/<id>/documents into a new case; nothing else of the folder is used.
 * Chosen by their document lists only (never from gold.json).
 */
export type SampleCase = { id: string; label: string; description: string }

export const SAMPLE_CASES: readonly SampleCase[] = [
  {
    id: "case_001",
    label: "case_001",
    description: "All four documents: order, card, clinical note, therapy record",
  },
  {
    id: "case_026",
    label: "case_026",
    description: "The demo case from the walkthrough",
  },
  {
    id: "case_008",
    label: "case_008",
    description: "Missing documents: no insurance card",
  },
]
