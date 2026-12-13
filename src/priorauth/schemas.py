"""Shared data contracts for PriorAuth Intelligence.

Every module (intake, policy search, rules, risk model, agents, API, UI) and the gold
labels in data/cases/ use these types. Change them only by team agreement: a field
renamed here breaks the other three areas.
"""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

POLICY_ID = "CRHP-RAD-014"
CPT_LUMBAR_MRI = "72148"


class _Model(BaseModel):
    """Base for all schemas: reject unknown fields so typos fail loudly."""

    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Enumerations
# ---------------------------------------------------------------------------


class CriterionId(StrEnum):
    C1 = "C1"  # active coverage
    C2 = "C2"  # complete order
    C3 = "C3"  # qualifying diagnosis
    C4 = "C4"  # six weeks of conservative care
    C5 = "C5"  # red-flag exception
    C6 = "C6"  # no lumbar MRI in 12 months
    C7 = "C7"  # required documents


class CriterionStatus(StrEnum):
    MET = "met"
    NOT_MET = "not_met"
    UNKNOWN = "unknown"
    EXCEPTION_APPLIES = "exception_applies"  # C4 only, when C5 waives it
    NOT_APPLICABLE = "not_applicable"  # C5 when no red flag is present


class DocumentType(StrEnum):
    """Page/document classes; also the labels for the page-type classifier."""

    REFERRAL_ORDER = "referral_order"
    CLINICAL_NOTE = "clinical_note"
    THERAPY_RECORD = "therapy_record"
    INSURANCE_CARD = "insurance_card"
    ELIGIBILITY_RECORD = "eligibility_record"
    PRIOR_IMAGING_REPORT = "prior_imaging_report"
    OTHER = "other"


class Route(StrEnum):
    """Which letter the Packet & QA agent drafts."""

    STANDARD = "standard"
    EXPEDITED = "expedited"
    REQUEST_DOCUMENTS = "request_documents"
    NOT_ELIGIBLE = "not_eligible"


class NextStep(StrEnum):
    """The fixed list of steps the Case Coordinator may choose from."""

    INTAKE_DOCUMENTS = "intake_documents"
    SEARCH_POLICY = "search_policy"
    ASSESS_READINESS = "assess_readiness"
    DRAFT_PACKET = "draft_packet"
    QA_PACKET = "qa_packet"
    AWAIT_APPROVAL = "await_approval"
    ANSWER_REVIEWER = "answer_reviewer"
    FINISH = "finish"


class RedFlag(StrEnum):
    """Values allowed in the `red_flags` fact; one per item in policy C5.1."""

    CAUDA_EQUINA = "cauda_equina"  # C5.1(a)
    NEURO_DEFICIT = "neuro_deficit"  # C5.1(b)
    MALIGNANCY = "malignancy"  # C5.1(c)
    INFECTION = "infection"  # C5.1(d)
    FRACTURE = "fracture"  # C5.1(e)


# C5.3: these red flags qualify the request for expedited review.
EXPEDITED_RED_FLAGS = frozenset({RedFlag.CAUDA_EQUINA, RedFlag.NEURO_DEFICIT})


class ApprovalDecision(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    CHANGES_REQUESTED = "changes_requested"
    REJECTED = "rejected"


# ---------------------------------------------------------------------------
# Documents and extracted facts
# ---------------------------------------------------------------------------


class SourceRef(_Model):
    """Where a fact came from. Every fact and every letter claim must carry one."""

    file: str = Field(description="File name inside the case folder, e.g. 'referral.pdf'.")
    page: int | None = Field(default=None, ge=1)
    line: int | None = Field(default=None, ge=1)
    quote: str | None = Field(default=None, description="Exact source text, kept short.")

    def label(self) -> str:
        parts = [self.file]
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if self.line is not None:
            parts.append(f"line {self.line}")
        return ", ".join(parts)


class CaseDocument(_Model):
    file: str
    doc_type: DocumentType = DocumentType.OTHER
    doc_type_confidence: float | None = Field(default=None, ge=0, le=1)
    is_scan: bool = False
    page_count: int = Field(default=1, ge=1)
    text: str | None = Field(default=None, description="Extracted or OCR text. Untrusted.")


class Fact(_Model):
    """One extracted value with its source.

    `name` uses the keys in FACT_NAMES so rules and evaluation can find it.
    """

    name: str
    value: Any
    source: SourceRef
    confidence: float | None = Field(default=None, ge=0, le=1)

    @field_validator("name")
    @classmethod
    def _known_name(cls, v: str) -> str:
        if v not in FACT_NAMES:
            raise ValueError(f"unknown fact name {v!r}; add it to FACT_NAMES by team agreement")
        return v


# Fact names the intake tool extracts and the rules engine reads.
# Date values are ISO strings (YYYY-MM-DD); code lists are lists of strings.
FACT_NAMES: frozenset[str] = frozenset(
    {
        # C1 coverage
        "member_id",
        "member_name",
        "member_dob",
        "plan_name",
        "plan_type",
        "coverage_start",
        "coverage_end",
        # C2 order
        "cpt_code",
        "ordering_provider_name",
        "ordering_provider_npi",
        "order_signed",
        "order_date",
        "planned_service_date",
        # C3 diagnosis
        "icd10_codes",
        "clinical_note_date",
        # C4 conservative care
        "conservative_care_type",
        "therapy_start_date",
        "therapy_end_date",
        "therapy_visit_count",
        "symptoms_persist",
        # C5 red flags
        "red_flags",
        # C6 prior imaging
        "prior_lumbar_mri_date",
        "new_neuro_findings",
        "surgery_planned",
    }
)


# ---------------------------------------------------------------------------
# Policy and readiness
# ---------------------------------------------------------------------------


class PolicyClause(_Model):
    clause_id: str = Field(description="e.g. 'C4.2'")
    criterion: CriterionId
    text: str
    policy_id: str = POLICY_ID

    def citation(self) -> str:
        return f"{self.policy_id} §{self.clause_id}"


class CriterionResult(_Model):
    criterion: CriterionId
    status: CriterionStatus
    rationale: str
    evidence: list[SourceRef] = Field(default_factory=list)
    policy_clauses: list[str] = Field(
        default_factory=list, description="Clause IDs relied on, e.g. ['C4.1', 'C4.3']."
    )
    conflicts: list[str] = Field(
        default_factory=list, description="Disagreements for the reviewer, e.g. therapy dates."
    )

    @model_validator(mode="after")
    def _status_fits_criterion(self) -> CriterionResult:
        if self.status is CriterionStatus.EXCEPTION_APPLIES and self.criterion is not CriterionId.C4:
            raise ValueError("exception_applies is only valid for C4")
        if self.status is CriterionStatus.NOT_APPLICABLE and self.criterion is not CriterionId.C5:
            raise ValueError("not_applicable is only valid for C5")
        return self


class MissingDocument(_Model):
    doc_type: DocumentType
    reason: str
    policy_clause: str = Field(description="e.g. 'C7.2'")


class RiskFactor(_Model):
    feature: str
    contribution: float = Field(description="SHAP value; positive raises return risk.")


class RiskScore(_Model):
    probability: float = Field(ge=0, le=1, description="Probability the packet is returned.")
    label: str = Field(description="'low' | 'medium' | 'high'")
    model_name: str
    top_factors: list[RiskFactor] = Field(default_factory=list)


class Readiness(_Model):
    """Output of the Readiness & Risk agent."""

    criteria: list[CriterionResult]
    missing_documents: list[MissingDocument] = Field(default_factory=list)
    route: Route
    risk: RiskScore | None = None

    @field_validator("criteria")
    @classmethod
    def _one_per_criterion(cls, v: list[CriterionResult]) -> list[CriterionResult]:
        ids = [c.criterion for c in v]
        if sorted(ids) != sorted(CriterionId):
            raise ValueError(f"need exactly one result per criterion C1-C7, got {ids}")
        return v

    def status_of(self, criterion: CriterionId) -> CriterionStatus:
        return next(c.status for c in self.criteria if c.criterion is criterion)


# ---------------------------------------------------------------------------
# Packet and QA
# ---------------------------------------------------------------------------


class LetterClaim(_Model):
    """One factual sentence in the letter and what supports it.

    QA rejects a claim whose fact sources are missing from the case facts or whose
    policy clauses do not exist in CRHP-RAD-014.
    """

    text: str
    fact_sources: list[SourceRef] = Field(default_factory=list)
    policy_clauses: list[str] = Field(default_factory=list)


class QAIssue(_Model):
    claim_index: int | None = None
    problem: str


class QAReport(_Model):
    passed: bool
    issues: list[QAIssue] = Field(default_factory=list)
    attempt: int = Field(ge=1)


class Packet(_Model):
    route: Route
    letter_text: str
    claims: list[LetterClaim]
    attachments: list[str] = Field(default_factory=list, description="Case files to include.")
    qa: QAReport | None = None


# ---------------------------------------------------------------------------
# Reviewer interaction and run guards
# ---------------------------------------------------------------------------


class ReviewerMessage(_Model):
    role: str = Field(description="'reviewer' | 'coordinator'")
    content: str
    citations: list[str] = Field(default_factory=list)
    at: datetime = Field(default_factory=datetime.now)


class Approval(_Model):
    decision: ApprovalDecision = ApprovalDecision.PENDING
    reviewer: str | None = None
    note: str | None = None
    decided_at: datetime | None = None


class RunGuards(_Model):
    max_steps: int = 25
    max_tokens: int = 200_000
    max_seconds: int = 300
    max_qa_attempts: int = 3
    steps_taken: int = 0
    tokens_used: int = 0
    cost_usd: float = 0.0


# ---------------------------------------------------------------------------
# LangGraph state
# ---------------------------------------------------------------------------


class CaseState(_Model):
    """The one typed state shared by the Coordinator and both specialist agents."""

    case_id: str
    case_dir: str = Field(description="The case's documents/ folder: the only files intake reads.")
    as_of: date = Field(
        default_factory=date.today,
        description="Date the request is prepared; rules measure time windows from it.",
    )
    documents: list[CaseDocument] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    policy_clauses: list[PolicyClause] = Field(default_factory=list)
    readiness: Readiness | None = None
    packet: Packet | None = None
    approval: Approval = Field(default_factory=Approval)
    next_step: NextStep | None = None
    step_history: list[NextStep] = Field(default_factory=list)
    reviewer_chat: list[ReviewerMessage] = Field(default_factory=list)
    guards: RunGuards = Field(default_factory=RunGuards)
    errors: list[str] = Field(default_factory=list)

    def facts_named(self, name: str) -> list[Fact]:
        return [f for f in self.facts if f.name == name]


# ---------------------------------------------------------------------------
# Gold labels (data/cases/<case_id>/gold.json)
# ---------------------------------------------------------------------------


class CaseCategory(StrEnum):
    COMPLETE = "complete"
    RED_FLAG = "red_flag"
    MISSING_DOCUMENTS = "missing_documents"
    CONFLICTING_DATES = "conflicting_dates"


class GoldCase(_Model):
    """Ground truth written first; the generator renders documents from it."""

    case_id: str
    category: CaseCategory
    split: str = Field(description="'dev' | 'test'")
    has_prompt_injection: bool = False
    as_of: date = Field(description="Date the request is prepared; rules measure windows from it.")
    facts: dict[str, Any] = Field(description="Fact name -> true value.")
    document_types: dict[str, DocumentType] = Field(description="File name -> true type.")
    criteria: dict[CriterionId, CriterionStatus]
    missing_documents: list[DocumentType] = Field(default_factory=list)
    route: Route
    details: dict[str, Any] = Field(
        default_factory=dict,
        description="Ungraded scenario detail for rendering: clinic names, exam findings, etc.",
    )

    @field_validator("facts")
    @classmethod
    def _known_facts(cls, v: dict[str, Any]) -> dict[str, Any]:
        unknown = set(v) - FACT_NAMES
        if unknown:
            raise ValueError(f"unknown fact names: {sorted(unknown)}")
        return v

    @field_validator("criteria")
    @classmethod
    def _all_criteria(cls, v: dict[CriterionId, CriterionStatus]) -> dict:
        if set(v) != set(CriterionId):
            raise ValueError("gold criteria must cover C1-C7")
        return v
