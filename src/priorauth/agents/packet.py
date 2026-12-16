"""Packet & QA agent, part 1: draft the letter.

TEMPLATE VERSION. Every sentence that states case data is a claim built from a criterion
result, so it carries that result's evidence and policy clauses. The LLM-drafted version
(gemini_packet.py) produces the same Packet/LetterClaim structure so the QA check works
unchanged.

The letter frame around the claims (date, greeting, opening, sign-off) is fixed text with no
case data, so QA needs no claim for it; compose_letter() is shared by both drafters so a
template letter and a Gemini letter look alike.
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

# ---------------------------------------------------------------------------
# Letter frame (no case data: never put a fact value here, it would bypass QA)
# ---------------------------------------------------------------------------

LETTER_HEADERS: dict[Route, str] = {
    Route.STANDARD: f"To: {PAYER}",
    Route.EXPEDITED: f"To: {PAYER}",
    Route.REQUEST_DOCUMENTS: "To: Ordering provider's office",
    Route.NOT_ELIGIBLE: (
        f"Internal note for staff: this request does not meet {POLICY_ID} and "
        "should not be sent as is."
    ),
}
CLOSING = "Prepared for staff review. Not submitted."
PAYER_ROUTES = (Route.STANDARD, Route.EXPEDITED)

_GREETINGS: dict[Route, str] = {
    Route.STANDARD: "Dear Utilization Management Reviewer,",
    Route.EXPEDITED: "Dear Utilization Management Reviewer,",
    Route.REQUEST_DOCUMENTS: "Hello,",
}
_SIGN_OFFS: dict[Route, str] = {
    Route.STANDARD: "Sincerely,\nPrior Authorization Staff, on behalf of the ordering provider",
    Route.EXPEDITED: "Sincerely,\nPrior Authorization Staff, on behalf of the ordering provider",
    Route.REQUEST_DOCUMENTS: "Thank you,\nPrior Authorization Staff",
}


def us(v: object) -> str:
    """ISO date string -> MM/DD/YYYY, the format used in clinic documents."""
    return date.fromisoformat(str(v)).strftime("%m/%d/%Y") if v else "unknown"


def compose_letter(
    route: Route, as_of: date | None, body: list[str], heading: list[str] = ()
) -> str:
    """Put the frame around the drafted text.

    `heading` (Re and Member lines) goes right under the address block, `body` (paragraphs)
    after the greeting. Payer letters end with CLOSING; the not-eligible internal note keeps
    its bare form (header + body)."""
    if route is Route.NOT_ELIGIBLE:
        return LETTER_HEADERS[route] + "\n\n" + "\n\n".join(body) + "\n"
    address = LETTER_HEADERS[route] + (f"\nDate: {as_of.strftime('%m/%d/%Y')}" if as_of else "")
    blocks = [address]
    if heading:
        blocks.append("\n".join(heading))
    blocks += [_GREETINGS[route], *body, _SIGN_OFFS[route]]
    if route in PAYER_ROUTES:
        blocks.append(CLOSING)
    return "\n\n".join(blocks) + "\n"


# ---------------------------------------------------------------------------
# Claims
# ---------------------------------------------------------------------------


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


def _open_item(c: CriterionResult) -> str:
    """'Conservative care (criterion C4): <rule rationale>' for the provider's office."""
    name = _CRITERION_NAMES[c.criterion]
    return f"{name[:1].upper()}{name[1:]} (criterion {c.criterion}): {c.rationale}"


def _therapy_value(state: CaseState, name: str) -> str:
    """C4.4: prefer the value found in the therapy records."""
    types = {d.file: d.doc_type for d in state.documents}
    facts = sorted(
        state.facts_named(name),
        key=lambda f: types.get(f.source.file) != DocumentType.THERAPY_RECORD,
    )
    return str(facts[0].value)


def _bullets(lines: list[str]) -> str:
    return "\n".join(f"- {x}" for x in lines)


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

    # Only the member details that were found (a missing card must not print "None").
    parts = [
        p
        for p, v in (
            (str(val("member_name")), val("member_name")),
            (f"ID {val('member_id')}", val("member_id")),
            (f"date of birth {us(val('member_dob'))}", val("member_dob")),
        )
        if v
    ]
    member = (
        _claim(
            "Member: " + ", ".join(parts), sources=srcs("member_name", "member_id", "member_dob")
        )
        if parts
        else None
    )

    if r.route in PAYER_ROUTES:
        return _approval_letter(state, r.route, by_id, member, val, srcs)
    if r.route is Route.REQUEST_DOCUMENTS:
        return _request_documents(state, by_id, member)
    return _not_eligible(by_id, member)


def _approval_letter(state, route, by_id, member, val, srcs) -> Packet:
    c4, c5 = by_id[CriterionId.C4], by_id[CriterionId.C5]
    expedited = route is Route.EXPEDITED
    re = _claim(
        f"Re: {'Expedited prior' if expedited else 'Prior'} authorization request for {STUDY} "
        f"under policy {POLICY_ID}",
        sources=srcs("cpt_code"),
        extra_clauses=["C2.1"] + (["C5.3"] if expedited else []),
    )
    heading = [re] + ([member] if member else [])

    codes = list(val("icd10_codes") or [])
    sections: list[tuple[str, LetterClaim]] = [
        (
            "Coverage",
            _claim(
                f"The member is enrolled in {val('plan_name')}, and coverage is active on the "
                f"planned service date of {us(val('planned_service_date'))}.",
                by_id[CriterionId.C1],
                sources=srcs("plan_name", "coverage_start", "coverage_end", "planned_service_date"),
            ),
        ),
        (
            "Order",
            _claim(
                f"{val('ordering_provider_name')} (NPI {val('ordering_provider_npi')}) ordered "
                f"the study on {us(val('order_date'))}, and the order is signed.",
                by_id[CriterionId.C2],
            ),
        ),
        (
            "Diagnosis",
            _claim(
                f"The clinical note dated {us(val('clinical_note_date'))} documents diagnosis "
                f"{'codes' if len(codes) > 1 else 'code'} {', '.join(codes)}.",
                by_id[CriterionId.C3],
            ),
        ),
    ]
    if c4.status is CriterionStatus.MET:
        start, end = (
            _therapy_value(state, "therapy_start_date"),
            _therapy_value(state, "therapy_end_date"),
        )
        care = str(val("conservative_care_type") or "conservative care").replace("_", " ")
        sections.append(
            (
                "Conservative care",
                _claim(
                    f"The member completed {care} from {us(start)} to {us(end)} "
                    f"({(date.fromisoformat(end) - date.fromisoformat(start)).days} days), "
                    "and symptoms persist despite this treatment.",
                    c4,
                ),
            )
        )
        if c4.conflicts:
            sections.append(
                (
                    "Note on therapy dates",
                    _claim(
                        "The documents give different therapy dates; as the policy directs, "
                        "the dates in the therapy records are used.",
                        c4,
                        ["C4.4"],
                        sources=srcs("therapy_start_date", "therapy_end_date"),
                    ),
                )
            )
    else:
        sections.append(
            (
                "Conservative care",
                _claim(
                    f"The clinical note documents {_red_flag_phrase(val('red_flags'))}"
                    ", so the conservative-care requirement is waived.",
                    c5,
                ),
            )
        )
    c6 = by_id[CriterionId.C6]
    sections.append(
        (
            "Prior imaging",
            _claim(
                "The member has had no lumbar spine MRI in the past 12 months."
                if c6.policy_clauses == ["C6.1"]
                else c6.rationale,
                c6,
            ),
        )
    )
    if expedited:
        flags = val("red_flags") or []
        sections.append(
            (
                "Expedited review",
                _claim(
                    f"Because of the red {'flags' if len(flags) > 1 else 'flag'} documented "
                    "above, we request expedited review under the policy.",
                    c5,
                    ["C5.3"],
                ),
            )
        )
    enclosed = _claim(
        "The following documents are enclosed:\n" + _bullets([d.file for d in state.documents]),
        by_id[CriterionId.C7],
    )

    body = [
        f"We are requesting {'expedited ' if expedited else ''}prior authorization for the study "
        "referenced above. Below is a summary of how the enclosed documentation addresses each "
        "requirement of the policy.",
        *(f"{label}: {c.text}" for label, c in sections),
        enclosed.text,
        "Thank you for your review. Please contact our office if you need anything further.",
    ]
    claims = heading + [c for _, c in sections] + [enclosed]
    return Packet(
        route=route,
        letter_text=compose_letter(route, state.as_of, body, [c.text for c in heading]),
        claims=claims,
        attachments=[d.file for d in state.documents],
    )


def _request_documents(state, by_id, member) -> Packet:
    missing = state.readiness.missing_documents
    open_items = [
        _claim(_open_item(c), c)
        for c in by_id.values()
        if c.status in (CriterionStatus.UNKNOWN, CriterionStatus.NOT_MET)
        # C7 only restates the missing documents, which are listed under "Please send".
        and not (c.criterion is CriterionId.C7 and missing)
    ]
    wanted = [_claim(m.reason.rstrip("."), extra_clauses=[m.policy_clause]) for m in missing]

    body = [
        f"We are preparing a prior authorization request for this patient under policy "
        f"{POLICY_ID}. Before we can send it to the health plan, we need your help with the "
        "items below."
    ]
    if open_items:
        body.append("Open items:\n" + _bullets([c.text for c in open_items]))
    if wanted:
        body.append("Please send the following documents:\n" + _bullets([c.text for c in wanted]))
    body.append("Once we have these, we can finish preparing the request.")

    # The Re line is fixed text (the CPT code is a constant here, not a fact: the order that
    # carries the code may be the missing document).
    heading = [f"Re: Documents needed for the prior authorization request for {STUDY}"]
    claims = ([member] if member else []) + open_items + wanted
    if member:
        heading.append(member.text)
    return Packet(
        route=Route.REQUEST_DOCUMENTS,
        letter_text=compose_letter(Route.REQUEST_DOCUMENTS, state.as_of, body, heading),
        claims=claims,
    )


def _not_eligible(by_id, member) -> Packet:
    claims = ([member] if member else []) + [
        _claim(
            f"Criterion {c.criterion} ({_CRITERION_NAMES[c.criterion]}) is not met. {c.rationale}",
            c,
        )
        for c in by_id.values()
        if c.status is CriterionStatus.NOT_MET
    ]
    return Packet(
        route=Route.NOT_ELIGIBLE,
        letter_text=compose_letter(Route.NOT_ELIGIBLE, None, [c.text for c in claims]),
        claims=claims,
    )
