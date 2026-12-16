"""Rule-based fact extraction: labelled lines and keyword lists (the extraction baseline).

Lines are first grouped into blocks: a line plus the lines a PDF wrapped it onto. A fact
is cited at the block's first line, as render.py does, and its value may come from any
line of the block. Every value goes through normalize(); a value that fails is left out.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

from priorauth.intake.normalize import (
    RED_FLAG_KEYWORDS,  # noqa: F401  (re-exported)
    SYMPTOMS_PERSIST_PHRASES,  # noqa: F401  (re-exported)
    find_dates,
    normalize,
)
from priorauth.intake.text import DocText, Line
from priorauth.schemas import DocumentType, Fact, SourceRef
from priorauth.tracing import doc_summary, facts_summary, traceable

D = DocumentType

FACTS_BY_TYPE: dict[DocumentType, frozenset[str]] = {
    D.REFERRAL_ORDER: frozenset(
        {
            "order_date",
            "member_name",
            "member_dob",
            "plan_name",
            "member_id",
            "cpt_code",
            "icd10_codes",
            "planned_service_date",
            "ordering_provider_name",
            "ordering_provider_npi",
            "order_signed",
        }
    ),
    D.CLINICAL_NOTE: frozenset(
        {
            "member_name",
            "member_dob",
            "clinical_note_date",
            "conservative_care_type",
            "therapy_start_date",
            "therapy_end_date",
            "therapy_visit_count",
            "symptoms_persist",
            "prior_lumbar_mri_date",
            "red_flags",
            "new_neuro_findings",
            "icd10_codes",
            "cpt_code",
            "surgery_planned",
        }
    ),
    D.THERAPY_RECORD: frozenset(
        {
            "conservative_care_type",
            "therapy_start_date",
            "therapy_end_date",
            "therapy_visit_count",
            "symptoms_persist",
        }
    ),
    D.INSURANCE_CARD: frozenset(
        {"plan_name", "member_name", "member_id", "plan_type", "coverage_start", "coverage_end"}
    ),
    D.ELIGIBILITY_RECORD: frozenset(
        {"member_name", "member_id", "plan_name", "plan_type", "coverage_start", "coverage_end"}
    ),
    D.PRIOR_IMAGING_REPORT: frozenset({"prior_lumbar_mri_date"}),
    D.OTHER: frozenset(),
}

# Label (text before the colon) -> facts it may state. Filtered by FACTS_BY_TYPE afterwards,
# so a label shared by several document types ("Plan", "Patient") is safe.
LABELS: dict[str, tuple[str, ...]] = {
    "Date of order": ("order_date",),
    "Patient": ("member_name", "member_dob"),
    "Date of birth": ("member_dob",),
    "Insurance": ("plan_name", "member_id"),
    "Requested study": ("cpt_code",),
    "Diagnosis": ("icd10_codes",),
    "Requested date of service": ("planned_service_date",),
    "Ordering provider": ("ordering_provider_name", "ordering_provider_npi"),
    "Signature": ("order_signed",),
    "Date of visit": ("clinical_note_date",),
    "Conservative care": (
        "conservative_care_type",
        "therapy_start_date",
        "therapy_end_date",
        "therapy_visit_count",
    ),
    "Prior imaging": ("prior_lumbar_mri_date",),
    "Red flags": ("red_flags",),
    "New neurologic findings since prior evaluation": ("new_neuro_findings",),
    "Assessment": ("icd10_codes",),
    "Plan": ("cpt_code", "plan_name"),
    "Surgery": ("surgery_planned",),
    "Plan of care": ("conservative_care_type", "therapy_start_date", "therapy_end_date"),
    "Total visits attended": ("therapy_visit_count",),
    "Member": ("member_name",),
    "Member ID": ("member_id",),
    "Plan type": ("plan_type",),
    "Effective": ("coverage_start",),
    "Coverage through": ("coverage_end",),
    "Coverage effective": ("coverage_start",),
    "Coverage ends": ("coverage_end",),
    "Date of exam": ("prior_lumbar_mri_date",),
}
# Labels that state no fact; known so they start a block and are never mistaken for others.
OTHER_LABELS = (
    "Provider",
    "Referring provider",
    "Therapist",
    "Group",
    "Status",
    "Verified on",
    "Impression",
    "Clinical reason",
    "Referred to",
    "Phone",
    "Electronically signed",
    "Signed",
    "Sex",
    "DOB",
    "NPI",
    "Prior authorization",
)
HEADINGS = (
    "History of present illness",
    "Examination",
    "Assessment and plan",
    "Visit log",
    "Discharge summary",
    "Progress Note",
)
ALL_LABELS = tuple(LABELS) + OTHER_LABELS
LABEL_THRESHOLD = 0.8
WRAP_MIN = 70  # a line this long may have wrapped onto the next one
OCR_WRAP_MIN = 30
NAME_FACTS = {"member_name", "ordering_provider_name", "plan_name"}
_CUT = re.compile(r"\s+(?:Sex|Member\s*[I1lL|][D0O]|NPI|DOB)\s*:.*$", re.IGNORECASE)
_VISIT = re.compile(r"^\s*V[il1|]s[il1|]t\s+\S{1,3}\s")


def _squash(s: str) -> str:
    return " ".join(s.split())


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, _squash(a).lower(), b.lower()).ratio()


def match_label(text: str) -> tuple[str | None, str]:
    """(best known label for the text before the first colon, the text after it)."""
    for sep_char in (":", "."):  # OCR sometimes reads the colon as a full stop
        head, sep, rest = text.partition(sep_char)
        if not sep or len(head) > 60:
            continue
        head = re.sub(r"^[^A-Za-z]+", "", head)  # leading speckle: "- Ordering provider"
        best = max(ALL_LABELS, key=lambda lb: _ratio(head, lb))
        if _ratio(head, best) >= LABEL_THRESHOLD:
            return best, rest.strip()
    return None, text


def _starts_block(line: Line) -> bool:
    text = line.text
    return (
        match_label(text)[0] is not None
        or bool(_VISIT.match(text))
        or any(_ratio(text, h) >= LABEL_THRESHOLD for h in HEADINGS)
        or text.lower().startswith("symptoms persist")
    )


def _continues(prev: Line, ln: Line) -> bool:
    """Is `ln` the wrapped rest of `prev`? OCR may shorten a wrapped line, so on OCR text a
    line of 30+ characters that does not end a sentence also counts."""
    if _starts_block(ln):
        return False
    tail = prev.text.rstrip()
    return len(tail) >= WRAP_MIN or (
        prev.ocr and len(tail) >= OCR_WRAP_MIN and tail[-1:] not in ".:"
    )


@dataclass(frozen=True)
class Block:
    lines: tuple[Line, ...]

    @property
    def first(self) -> Line:
        return self.lines[0]

    @property
    def text(self) -> str:
        return " ".join(ln.text for ln in self.lines)


def blocks(doc: DocText) -> list[Block]:
    """Group wrapped continuation lines with the line they continue."""
    out: list[list[Line]] = []
    for ln in doc.lines:
        if out and _continues(out[-1][-1], ln):
            out[-1].append(ln)
        else:
            out.append([ln])
    return [Block(tuple(b)) for b in out]


def _raw_for(fact: str, rest: str) -> str | None:
    if fact in NAME_FACTS:
        return _CUT.sub("", rest)
    if fact == "therapy_start_date":
        dates = find_dates(rest)
        return rest if dates else None
    if fact == "therapy_end_date":
        dates = find_dates(rest)
        if len(dates) < 2:
            return None
        y, m, d = dates[1].split("-")
        return f"{m}/{d}/{y}"
    return rest


@traceable(
    name="intake.extract_rules",
    process_inputs=lambda i: {"doc": doc_summary(i.get("doc")), "doc_type": i.get("doc_type")},
    process_outputs=facts_summary,
)
def extract_rules(doc: DocText, doc_type: DocumentType) -> list[Fact]:
    allowed = FACTS_BY_TYPE[doc_type]
    if not allowed:
        return []
    found: list[tuple[str, object, Line]] = []

    def add(name: str, raw: str | None, line: Line) -> None:
        if name in allowed and raw is not None:
            ok, value = normalize(name, raw)
            if ok:
                found.append((name, value, line))

    bs = blocks(doc)
    visits: list[Block] = []
    for i, b in enumerate(bs):
        label, rest = match_label(b.text)
        if label in LABELS:
            for fact in LABELS[label]:
                add(fact, _raw_for(fact, rest), b.first)
        elif _VISIT.match(b.text):
            visits.append(b)
        elif b.text.lower().startswith("symptoms persist") or (
            i > 0 and _ratio(bs[i - 1].text, "Discharge summary") >= LABEL_THRESHOLD
        ):
            add("symptoms_persist", b.text, b.first)  # note line, or discharge paragraph
        elif (
            label is None
            and ":" not in b.text
            and "CRHP" in b.text.upper()
            and not any(n == "plan_name" for n, _, _ in found)
        ):
            add("plan_name", b.text, b.first)  # the card's unlabelled plan line
    if visits:
        add("therapy_start_date", visits[0].text, visits[0].first)
        add("therapy_end_date", visits[-1].text, visits[-1].first)

    facts, seen = [], set()
    for name, value, line in found:
        key = (name, line.page, line.number)
        if key in seen:
            continue
        seen.add(key)
        facts.append(
            Fact(
                name=name,
                value=value,
                confidence=0.9 if line.ocr else 1.0,
                source=SourceRef(
                    file=doc.file, page=line.page, line=line.number, quote=line.text[:200]
                ),
            )
        )
    return facts
