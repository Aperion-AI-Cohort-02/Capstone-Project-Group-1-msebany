"""Features for the return-risk model, from what the pipeline knows at run time.

Inputs are only the rules engine's Readiness, the facts intake extracted and the case
documents as intake saw them. Never gold labels, sources.json or clean copies: the same
function builds training rows (from simulated intake) and scores real cases.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from priorauth.rules.engine import QUALIFYING_ICD10
from priorauth.schemas import (
    EXPEDITED_RED_FLAGS,
    CaseDocument,
    CriterionId,
    CriterionStatus,
    DocumentType,
    Fact,
    Readiness,
    Route,
)

LOW_CONFIDENCE = 0.7

FEATURES: list[str] = [
    # criterion statuses
    *(f"{c.value.lower()}_{s}" for c in CriterionId for s in ("not_met", "unknown")),
    "c4_exception",
    "n_met",
    "n_not_met",
    "n_unknown",
    # route
    *(f"route_{r.value}" for r in Route),
    # documents
    "n_documents",
    "n_missing_documents",
    "n_scanned",
    "share_scanned",
    "n_unclassified_documents",
    "min_doc_type_confidence",
    # facts
    "n_facts",
    "mean_fact_confidence",
    "min_fact_confidence",
    "share_low_confidence_facts",
    "n_conflicts",
    # clinical content
    "therapy_days",
    "therapy_visits",
    "care_is_physical_therapy",
    "care_documented",
    "n_red_flags",
    "expedited_red_flag",
    "nonspecific_diagnosis",
    "prior_mri_within_year",
    "order_to_service_days",
]


def _date(v: Any) -> date | None:
    try:
        return date.fromisoformat(str(v)) if v else None
    except ValueError:
        return None


def _first(facts: list[Fact], name: str, prefer_files: set[str] | None = None) -> Any:
    found = [f for f in facts if f.name == name]
    if prefer_files:
        found.sort(key=lambda f: f.source.file not in prefer_files)  # stable sort
    return found[0].value if found else None


def features(readiness: Readiness, facts: list[Fact],
             documents: list[CaseDocument]) -> dict[str, float]:
    """One row of model inputs, in FEATURES order. Pure: no I/O, same input, same output."""
    x: dict[str, float] = {}
    status = {c.criterion: c.status for c in readiness.criteria}
    for c in CriterionId:
        x[f"{c.value.lower()}_not_met"] = float(status[c] is CriterionStatus.NOT_MET)
        x[f"{c.value.lower()}_unknown"] = float(status[c] is CriterionStatus.UNKNOWN)
    x["c4_exception"] = float(status[CriterionId.C4] is CriterionStatus.EXCEPTION_APPLIES)
    x["n_met"] = float(sum(s is CriterionStatus.MET for s in status.values()))
    x["n_not_met"] = float(sum(s is CriterionStatus.NOT_MET for s in status.values()))
    x["n_unknown"] = float(sum(s is CriterionStatus.UNKNOWN for s in status.values()))
    for r in Route:
        x[f"route_{r.value}"] = float(readiness.route is r)

    n_docs = len(documents)
    n_scan = sum(d.is_scan for d in documents)
    type_conf = [d.doc_type_confidence for d in documents if d.doc_type_confidence is not None]
    x["n_documents"] = float(n_docs)
    x["n_missing_documents"] = float(len(readiness.missing_documents))
    x["n_scanned"] = float(n_scan)
    x["share_scanned"] = n_scan / n_docs if n_docs else 0.0
    x["n_unclassified_documents"] = float(sum(d.doc_type is DocumentType.OTHER
                                              for d in documents))
    x["min_doc_type_confidence"] = float(min(type_conf)) if type_conf else 1.0

    conf = [f.confidence if f.confidence is not None else 1.0 for f in facts]
    x["n_facts"] = float(len(facts))
    x["mean_fact_confidence"] = sum(conf) / len(conf) if conf else 0.0
    x["min_fact_confidence"] = min(conf) if conf else 0.0
    x["share_low_confidence_facts"] = (sum(c < LOW_CONFIDENCE for c in conf) / len(conf)
                                       if conf else 0.0)
    x["n_conflicts"] = float(sum(len(c.conflicts) for c in readiness.criteria))

    # Therapy record values win over the note, as in policy C4.4.
    pt_files = {d.file for d in documents if d.doc_type is DocumentType.THERAPY_RECORD}
    start = _date(_first(facts, "therapy_start_date", pt_files))
    end = _date(_first(facts, "therapy_end_date", pt_files))
    x["therapy_days"] = float((end - start).days) if start and end else 0.0
    visits = _first(facts, "therapy_visit_count", pt_files)
    try:
        x["therapy_visits"] = float(visits) if visits is not None else 0.0
    except (TypeError, ValueError):
        x["therapy_visits"] = 0.0
    care = _first(facts, "conservative_care_type", pt_files)
    x["care_is_physical_therapy"] = float(care == "physical_therapy")
    x["care_documented"] = float(care is not None)

    flags = set(_first(facts, "red_flags") or [])
    x["n_red_flags"] = float(len(flags))
    x["expedited_red_flag"] = float(bool(flags & {f.value for f in EXPEDITED_RED_FLAGS}))
    codes = list(_first(facts, "icd10_codes") or [])
    x["nonspecific_diagnosis"] = float(bool(codes) and not set(codes) & QUALIFYING_ICD10)
    c6 = next(c for c in readiness.criteria if c.criterion is CriterionId.C6)
    # The engine cites C6.2 only when a prior lumbar MRI falls within 12 months.
    x["prior_mri_within_year"] = float("C6.2" in c6.policy_clauses)
    order, service = _date(_first(facts, "order_date")), _date(_first(facts,
                                                                      "planned_service_date"))
    x["order_to_service_days"] = float((service - order).days) if order and service else 0.0
    return {k: float(x[k]) for k in FEATURES}
