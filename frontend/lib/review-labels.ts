import type { components } from "@/lib/api/schema"

type Schemas = components["schemas"]
export type Route = Schemas["Route"]
export type DocumentType = Schemas["DocumentType"]
export type SourceRef = Schemas["SourceRef"]
export type DocumentInfo = Schemas["DocumentInfo"]

/** Plain names for the rules engine's routes (which letter the packet uses). */
export const ROUTE_LABELS: Record<Route, string> = {
  standard: "Standard",
  expedited: "Expedited",
  request_documents: "Request documents",
  not_eligible: "Not eligible",
}

/** Plain names for document classes (MissingDocument.doc_type). */
export const DOC_TYPE_LABELS: Record<DocumentType, string> = {
  referral_order: "Referral order",
  clinical_note: "Clinical note",
  therapy_record: "Therapy record",
  insurance_card: "Insurance card",
  eligibility_record: "Eligibility record",
  prior_imaging_report: "Prior imaging report",
  other: "Other document",
}

/** Plain names for the risk model's inputs (src/priorauth/risk/features.py FEATURES). */
const FEATURE_LABELS: Record<string, string> = {
  c4_exception: "C4 exception applies",
  n_met: "Criteria met",
  n_not_met: "Criteria not met",
  n_unknown: "Criteria unknown",
  n_documents: "Number of documents",
  n_missing_documents: "Missing documents",
  n_scanned: "Scanned documents",
  share_scanned: "Share of scanned pages",
  n_unclassified_documents: "Unclassified documents",
  min_doc_type_confidence: "Lowest document-type confidence",
  n_facts: "Facts found",
  mean_fact_confidence: "Average fact confidence",
  min_fact_confidence: "Lowest fact confidence",
  share_low_confidence_facts: "Share of low-confidence facts",
  n_conflicts: "Conflicts",
  therapy_days: "Days of therapy",
  therapy_visits: "Therapy visits",
  care_is_physical_therapy: "Care is physical therapy",
  care_documented: "Care documented",
  n_red_flags: "Red flags",
  expedited_red_flag: "Expedited red flag",
  nonspecific_diagnosis: "Non-specific diagnosis",
  prior_mri_within_year: "MRI in the last 12 months",
  order_to_service_days: "Days from order to service",
}

const CRITERION_FEATURE = /^c([1-7])_(not_met|unknown)$/
const ROUTE_FEATURE = /^route_(.+)$/

export function riskFactorLabel(feature: string): string {
  if (FEATURE_LABELS[feature]) return FEATURE_LABELS[feature]
  const criterion = CRITERION_FEATURE.exec(feature)
  if (criterion) return `C${criterion[1]} ${criterion[2] === "not_met" ? "not met" : "unknown"}`
  const route = ROUTE_FEATURE.exec(feature)
  const routeName = route?.[1]
  if (routeName && routeName in ROUTE_LABELS) return `Route: ${ROUTE_LABELS[routeName as Route]}`
  const words = feature.replace(/_/g, " ").trim()
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** The name a reviewer knows: the uploaded file name when the server renamed it. */
export function displayFileName(file: string, documents: DocumentInfo[] = []): string {
  return documents.find((d) => d.name === file)?.original_name ?? file
}

/** Short citation text, e.g. "card.jpg p1 L4". */
export function citationText(ref: SourceRef, documents: DocumentInfo[] = []): string {
  const parts = [displayFileName(ref.file, documents)]
  if (ref.page != null) parts.push(`p${ref.page}`)
  if (ref.line != null) parts.push(`L${ref.line}`)
  return parts.join(" ")
}

/** Spoken citation, e.g. "card.jpg, page 1, line 4". */
export function citationSpoken(ref: SourceRef, documents: DocumentInfo[] = []): string {
  const parts = [displayFileName(ref.file, documents)]
  if (ref.page != null) parts.push(`page ${ref.page}`)
  if (ref.line != null) parts.push(`line ${ref.line}`)
  return parts.join(", ")
}

export function sameRef(a: SourceRef | null | undefined, b: SourceRef | null | undefined) {
  return !!a && !!b && a.file === b.file && a.page === b.page && a.line === b.line
}

/** A reviewer's name as decision records show it: a deleted account keeps its name on record
 * with "(account closed)", so readers see the person no longer has access (guide ch. 5). */
export function reviewerLabel(reviewer: string, accountClosed: boolean | undefined): string {
  return accountClosed ? `${reviewer} (account closed)` : reviewer
}
