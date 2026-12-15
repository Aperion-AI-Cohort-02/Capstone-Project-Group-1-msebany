"""Packet & QA agent, part 1 (Gemini version): draft the letter from cited facts.

Gemini writes the letter's sentences; it does not decide anything. The route comes from the
rules (state.readiness.route) and the deterministic QA check (qa.py, unchanged) still decides
whether the letter may go to the reviewer.

What Gemini sees: the route, each criterion's result and rationale, the missing documents,
the validated facts as numbered lines (citations.fact_lines: values and source labels, never
document text or source quotes) and the policy clauses found for the case. On a redraft it
also sees its previous claims and QA's issues.

Each claim cites fact IDs (F1, F2, ...) and/or clause IDs (C4.2). Fact IDs are mapped back to
the facts' SourceRefs and unknown IDs are dropped; clause IDs are kept as given so QA can
reject unknown ones. A failed call (or an empty letter) returns None and the graph uses the
template drafter (packet.draft_packet) for that attempt.
"""

from __future__ import annotations

from pydantic import BaseModel

from priorauth.agents.citations import fact_lines, number_facts, resolve
from priorauth.agents.packet import PAYER, STUDY
from priorauth.gemini import Usage, generate_json
from priorauth.schemas import POLICY_ID, CaseState, LetterClaim, Packet, Route


class DraftClaim(BaseModel):
    text: str
    facts: list[str]
    clauses: list[str]


class Draft(BaseModel):
    claims: list[DraftClaim]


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
_CLOSED_ROUTES = (Route.STANDARD, Route.EXPEDITED)

_PURPOSE: dict[Route, str] = {
    Route.STANDARD: "a prior-authorization request letter to the payer, standard review",
    Route.EXPEDITED: (
        "a prior-authorization request letter to the payer asking for expedited "
        "review because of the documented red flags"
    ),
    Route.REQUEST_DOCUMENTS: (
        "a note to the ordering provider's office listing what is missing "
        "or unclear before the request can be sent"
    ),
    Route.NOT_ELIGIBLE: (
        "an internal note for staff explaining which criteria are not met, so "
        "the request is not sent as is"
    ),
}

SYSTEM = (
    "You draft administrative prior-authorization paperwork for a lumbar spine MRI "
    f"({STUDY}) under payer policy {POLICY_ID}. The letter is administrative: do not diagnose, "
    "do not give medical opinions, and do not argue medical necessity beyond the documented "
    "facts you are given. The route and every criterion result were decided by deterministic "
    "rules; restate them, never change or question them. Write the letter as a list of "
    "claims, one short factual sentence each, in letter order. Every claim must cite the fact "
    "IDs (e.g. F3) whose values it states and/or the policy clause IDs (e.g. C4.2) it relies "
    "on, using only IDs from the lists you are given. Copy names, IDs, codes and numbers "
    "exactly as the facts give them, and write dates as MM/DD/YYYY. Do not state any date, "
    "code, number or name that is not in the facts. Do not include a greeting, address line, "
    "signature or closing: those are added for you."
)


def _criteria_lines(state: CaseState) -> str:
    return "\n".join(
        f"{c.criterion}: {c.status.value} - {c.rationale} (clauses: {', '.join(c.policy_clauses)})"
        for c in state.readiness.criteria
    )


def _previous_section(previous: Packet) -> str:
    claims = "\n".join(
        f"[{i}] {c.text} (clauses: {', '.join(c.policy_clauses) or 'none'}; "
        f"sources: {'; '.join(s.label() for s in c.fact_sources) or 'none'})"
        for i, c in enumerate(previous.claims)
    )
    issues = "\n".join(
        f"- claim [{i.claim_index}]: {i.problem}" if i.claim_index is not None else f"- {i.problem}"
        for i in previous.qa.issues
    )
    return (
        f"\n\nYour previous draft failed the QA check (attempt {previous.qa.attempt}). "
        f"Previous claims:\n{claims}\n\nQA issues to fix:\n{issues}\n\n"
        "Write the whole letter again. Fix every issue: remove or correct any value that "
        "does not match a fact, and cite only fact and clause IDs from the lists above."
    )


def build_prompt(state: CaseState, numbered: dict, previous: Packet | None = None) -> str:
    """The drafting prompt: rule results, facts and clauses only; never document text."""
    r = state.readiness
    missing = (
        "\n".join(
            f"- {m.doc_type.value}: {m.reason} (clause {m.policy_clause})"
            for m in r.missing_documents
        )
        or "none"
    )
    clauses = "\n".join(f"{c.clause_id}: {c.text}" for c in state.policy_clauses) or "none"
    prompt = (
        f"Route (decided by the rules): {r.route.value}. Write {_PURPOSE[r.route]}.\n\n"
        f"Criterion results (decided by the rules):\n{_criteria_lines(state)}\n\n"
        f"Missing documents:\n{missing}\n\n"
        f"Validated facts (ID name = value (source)):\n{fact_lines(numbered)}\n\n"
        f"Policy clauses:\n{clauses}\n\n"
        'Answer as JSON: {"claims": [{"text": ..., "facts": [fact IDs], '
        '"clauses": [clause IDs]}]}.'
    )
    if previous is not None and previous.qa is not None and not previous.qa.passed:
        prompt += _previous_section(previous)
    return prompt


def gemini_draft(
    state: CaseState, previous: Packet | None = None, *, client=None
) -> tuple[Packet | None, Usage]:
    """Gemini's letter as a Packet (route from the rules), or None when the call fails."""
    r = state.readiness
    if r is None:
        raise ValueError("readiness must be assessed before drafting")
    numbered = number_facts(state.facts)
    answer, usage = generate_json(
        build_prompt(state, numbered, previous), Draft, SYSTEM, client=client
    )
    drafted = [c for c in answer.claims if c.text.strip()] if answer is not None else []
    if not drafted:  # an empty letter would pass QA trivially: treat it as a failed call
        return None, usage

    claims = []
    for c in drafted:
        facts, _unknown = resolve(c.facts, numbered)  # unknown IDs dropped
        sources = list(
            {(f.source.file, f.source.page, f.source.line): f.source for f in facts}.values()
        )
        claims.append(
            LetterClaim(
                text=c.text.strip(),
                fact_sources=sources,
                policy_clauses=[x.strip() for x in c.clauses],
            )
        )
    body = "\n\n".join(c.text for c in claims)
    letter = f"{LETTER_HEADERS[r.route]}\n\n{body}\n"
    if r.route in _CLOSED_ROUTES:
        letter += f"\n{CLOSING}\n"
    attachments = [d.file for d in state.documents] if r.route in _CLOSED_ROUTES else []
    return Packet(route=r.route, letter_text=letter, claims=claims, attachments=attachments), usage
