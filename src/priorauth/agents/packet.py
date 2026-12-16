"""Packet & QA agent, part 1: draft the letter.

TEMPLATE VERSION. Every sentence is built from a criterion result, so it carries that
result's evidence and policy clauses. The LLM-drafted version (owner #4) must produce
the same Packet/LetterClaim structure so the QA check works unchanged.
"""

from __future__ import annotations

from datetime import date

from priorauth.schemas import (
    POLICY_ID,
    CaseState,
    CriterionId,
    CriterionResult,
    CriterionStatus,
    DocumentType,
    LetterClaim,
    Packet,
    Route,
)
from priorauth.tracing import traceable

PAYER = "Cedar Ridge Health Plan, Utilization Management"
STUDY = "MRI of the lumbar spine without contrast (CPT 72148)"


def us(v: object) -> str:
    """ISO date string -> MM/DD/YYYY, the format used in clinic documents."""
    return date.fromisoformat(str(v)).strftime("%m/%d/%Y") if v else "unknown"


def _claim(
    text: str, result: CriterionResult | None = None, extra_clauses: list[str] = (), sources=None
) -> LetterClaim:
    return LetterClaim(
        text=text,
        fact_sources=list(sources if sources is not None else (result.evidence if result else [])),
        policy_clauses=list(
            dict.fromkeys((result.policy_clauses if result else []) + list(extra_clauses))
        ),
    )


# Policy C5.1(a)-(e) wording, so the sentence claims no more than the red_flags fact does.
_RED_FLAG_WORDS = {
    "cauda_equina": "signs of cauda equina syndrome",
    "neuro_deficit": "a progressive or severe neurologic deficit",
    "malignancy": "suspected malignancy",
    "infection": "suspected infection",
    "fracture": "suspected fracture",
}

_CRITERION_NAMES = {
    CriterionId.C1: "active coverage",
    CriterionId.C2: "complete order",
    CriterionId.C3: "qualifying diagnosis",
    CriterionId.C4: "conservative care",
    CriterionId.C5: "red-flag exception",
    CriterionId.C6: "prior lumbar imaging",
    CriterionId.C7: "required documents",
}


def _red_flag_phrase(flags) -> str:
    """['neuro_deficit'] -> 'a progressive neurologic deficit, a red flag under the policy'."""
    words = [_RED_FLAG_WORDS.get(str(f), str(f).replace("_", " ")) for f in flags or []]
    if not words:
        return "red flags under the policy"
    if len(words) == 1:
        return f"{words[0]}, a red flag under the policy"
    listed = ", ".join(words[:-1]) + " and " + words[-1]
    return f"{listed}, which are red flags under the policy"


def _criterion(c: CriterionResult) -> str:
    return f"Criterion {c.criterion} ({_CRITERION_NAMES[c.criterion]})"


def _lower_first(s: str) -> str:
    return s[:1].lower() + s[1:] if s[:2].upper() != s[:2] else s


def _therapy_value(state: CaseState, name: str) -> str:
    """C4.4: prefer the value found in the therapy records."""
    types = {d.file: d.doc_type for d in state.documents}
    facts = sorted(
        state.facts_named(name),
        key=lambda f: types.get(f.source.file) != DocumentType.THERAPY_RECORD,
    )
    return str(facts[0].value)


def _trace_in(inputs: dict) -> dict:
    state = inputs.get("state")
    readiness = getattr(state, "readiness", None)
    return {
        "case_id": getattr(state, "case_id", None),
        "route": readiness.route.value if readiness else None,
    }


def _trace_out(p: Packet) -> dict:
    # The letter and claims are built from case data: sizes and file names only.
    return {
        "route": p.route.value,
        "claims": len(p.claims),
        "letter_characters": len(p.letter_text),
        "attachments": list(p.attachments),
    }


@traceable(name="packet.draft", process_inputs=_trace_in, process_outputs=_trace_out)
def draft_packet(state: CaseState) -> Packet:
    r = state.readiness
    if r is None:
        raise ValueError("readiness must be assessed before drafting")
    by_id = {c.criterion: c for c in r.criteria}

    def val(name: str):
        f = state.facts_named(name)
        return f[0].value if f else None

    def srcs(*names: str):
        return [f.source for n in names for f in state.facts_named(n)]

    member = _claim(
        f"Member: {val('member_name')}, ID {val('member_id')}, "
        f"date of birth {us(val('member_dob'))}.",
        sources=srcs("member_name", "member_id", "member_dob"),
    )

    if r.route in (Route.STANDARD, Route.EXPEDITED):
        return _approval_letter(state, r.route, by_id, member, val, srcs)
    if r.route is Route.REQUEST_DOCUMENTS:
        return _request_documents(state, by_id, member)
    return _not_eligible(by_id, member)


def _approval_letter(state, route, by_id, member, val, srcs) -> Packet:
    c4, c5 = by_id[CriterionId.C4], by_id[CriterionId.C5]
    claims = [
        _claim(
            f"Re: Prior authorization request for {STUDY}, per policy {POLICY_ID}.",
            sources=srcs("cpt_code"),
            extra_clauses=["C2.1"],
        ),
        member,
        _claim(
            f"The member has active coverage under {val('plan_name')} on the planned "
            f"service date {us(val('planned_service_date'))}.",
            by_id[CriterionId.C1],
            sources=srcs("plan_name", "coverage_start", "coverage_end", "planned_service_date"),
        ),
        _claim(
            f"{val('ordering_provider_name')} (NPI {val('ordering_provider_npi')}) ordered "
            f"the study on {us(val('order_date'))}; the order is signed.",
            by_id[CriterionId.C2],
        ),
        _claim(
            f"The diagnosis is {', '.join(val('icd10_codes') or [])}, documented in the "
            f"clinical note of {us(val('clinical_note_date'))}.",
            by_id[CriterionId.C3],
        ),
    ]
    if c4.status is CriterionStatus.MET:
        start, end = (
            _therapy_value(state, "therapy_start_date"),
            _therapy_value(state, "therapy_end_date"),
        )
        care = str(val("conservative_care_type") or "conservative care").replace("_", " ")
        claims.append(
            _claim(
                f"The member completed {care} from {us(start)} to {us(end)} "
                f"({(date.fromisoformat(end) - date.fromisoformat(start)).days} days), "
                "and symptoms persist despite it.",
                c4,
            )
        )
        if c4.conflicts:
            claims.append(
                _claim(
                    "Therapy dates differ between documents; the dates in the "
                    "therapy records are used.",
                    c4,
                    ["C4.4"],
                    sources=srcs("therapy_start_date", "therapy_end_date"),
                )
            )
    else:
        claims.append(
            _claim(
                f"The clinical note documents {_red_flag_phrase(val('red_flags'))}"
                ", so the conservative-care requirement is waived.",
                c5,
            )
        )
    claims.append(
        _claim(
            "The member has had no lumbar spine MRI in the past 12 months."
            if by_id[CriterionId.C6].policy_clauses == ["C6.1"]
            else by_id[CriterionId.C6].rationale,
            by_id[CriterionId.C6],
        )
    )
    if route is Route.EXPEDITED:
        claims.append(
            _claim("Because of the red flags above, we request expedited review.", c5, ["C5.3"])
        )
    claims.append(
        _claim(
            "Enclosed: " + ", ".join(d.file for d in state.documents) + ".", by_id[CriterionId.C7]
        )
    )
    body = "\n\n".join(c.text for c in claims)
    letter = f"To: {PAYER}\n\n{body}\n\nPrepared for staff review. Not submitted.\n"
    return Packet(
        route=route,
        letter_text=letter,
        claims=claims,
        attachments=[d.file for d in state.documents],
    )


def _request_documents(state, by_id, member) -> Packet:
    claims = [member]
    for c in by_id.values():
        if c.status in (CriterionStatus.UNKNOWN, CriterionStatus.NOT_MET):
            claims.append(_claim(f"{_criterion(c)} needs attention. {c.rationale}", c))
    for m in state.readiness.missing_documents:
        claims.append(
            _claim(f"Please provide the {_lower_first(m.reason)}.", extra_clauses=[m.policy_clause])
        )
    body = "\n\n".join(c.text for c in claims)
    letter = (
        f"To: Ordering provider's office\n\nRe: Documents needed before the prior "
        f"authorization request for {STUDY} can be sent.\n\n{body}\n"
    )
    return Packet(route=Route.REQUEST_DOCUMENTS, letter_text=letter, claims=claims)


def _not_eligible(by_id, member) -> Packet:
    claims = [member] + [
        _claim(f"{_criterion(c)} is not met. {c.rationale}", c)
        for c in by_id.values()
        if c.status is CriterionStatus.NOT_MET
    ]
    body = "\n\n".join(c.text for c in claims)
    letter = (
        f"Internal note for staff: this request does not meet {POLICY_ID} and should "
        f"not be sent as is.\n\n{body}\n"
    )
    return Packet(route=Route.NOT_ELIGIBLE, letter_text=letter, claims=claims)
