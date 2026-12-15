"""Gemini letter drafting: cited claims mapped to sources, route from the rules, QA decides."""

import json

import pytest

pytest.importorskip("faker")  # data extra (the generator's INJECTIONS list)
# agents extra: gemini.generate_json builds every request with google.genai.types, even with
# FakeGemini as the client; without the SDK each draft is None and these tests cannot check it.
pytest.importorskip("google.genai")

from conftest import AS_OF, CASE_001
from fakes import FakeGemini

from priorauth.agents.citations import number_facts
from priorauth.agents.gemini_packet import (
    CLOSING,
    LETTER_HEADERS,
    Draft,
    DraftClaim,
    gemini_draft,
)
from priorauth.agents.packet import STUDY, draft_packet, us
from priorauth.agents.qa import qa_check
from priorauth.generator.scenarios import INJECTIONS
from priorauth.intake.oracle import oracle_intake
from priorauth.policy.loader import load_policy
from priorauth.rules.engine import assess
from priorauth.schemas import CaseState, QAIssue, QAReport, Route


def case_state() -> CaseState:
    documents, facts = oracle_intake(CASE_001 / "documents")
    return CaseState(
        case_id="case_001",
        case_dir=str(CASE_001 / "documents"),
        as_of=AS_OF,
        documents=documents,
        facts=facts,
        policy_clauses=list(load_policy()),
        readiness=assess(facts, documents, AS_OF),
    )


def fid(s: CaseState, name: str) -> str:
    """The first fact ID for a fact name."""
    return next(k for k, f in number_facts(s.facts).items() if f.name == name)


def answer(*claims: DraftClaim) -> str:
    return Draft(claims=list(claims)).model_dump_json()


def good_draft(s: CaseState) -> str:
    """A letter built only from case_001's facts, cited with real IDs and clauses."""
    v = {f.name: f.value for f in reversed(s.facts)}  # first fact wins
    return answer(
        DraftClaim(
            text=f"Re: Prior authorization request for {STUDY}.",
            facts=[fid(s, "cpt_code")],
            clauses=["C2.1"],
        ),
        DraftClaim(
            text=f"Member: {v['member_name']}, ID {v['member_id']}, date of birth "
            f"{us(v['member_dob'])}.",
            facts=[fid(s, "member_name"), fid(s, "member_id"), fid(s, "member_dob")],
            clauses=[],
        ),
        DraftClaim(
            text=f"{v['ordering_provider_name']} (NPI {v['ordering_provider_npi']}) "
            f"signed the order on {us(v['order_date'])}.",
            facts=[fid(s, "ordering_provider_npi"), fid(s, "order_date")],
            clauses=["C2.2", "C2.4"],
        ),
        DraftClaim(
            text=f"The diagnosis is {v['icd10_codes'][0]}.",
            facts=[fid(s, "icd10_codes")],
            clauses=["C3.1"],
        ),
        DraftClaim(
            text=f"Physical therapy ran from {us(v['therapy_start_date'])} to "
            f"{us(v['therapy_end_date'])} and symptoms persist.",
            facts=[
                fid(s, "therapy_start_date"),
                fid(s, "therapy_end_date"),
                fid(s, "symptoms_persist"),
            ],
            clauses=["C4.1", "C4.2"],
        ),
    )


def test_claims_map_fact_ids_to_sources():
    s = case_state()
    fake = FakeGemini(
        [answer(DraftClaim(text="Member ID CRH448120937.", facts=["F1", "F99"], clauses=["C1.1"]))]
    )
    packet, usage = gemini_draft(s, client=fake)
    assert packet.claims[0].fact_sources == [s.facts[0].source]  # F99 dropped
    assert packet.claims[0].policy_clauses == ["C1.1"]
    assert usage.total == 120


def test_letter_contains_every_claim_and_route_header():
    s = case_state()
    packet, _ = gemini_draft(s, client=FakeGemini([good_draft(s)]))
    assert packet.letter_text.startswith(LETTER_HEADERS[Route.STANDARD])
    assert packet.letter_text.rstrip().endswith(CLOSING)
    for claim in packet.claims:
        assert claim.text in packet.letter_text
    assert packet.attachments == [d.file for d in s.documents]


def test_route_comes_from_rules():
    s = case_state()
    assert s.readiness.route is Route.STANDARD
    fake = FakeGemini(
        [
            answer(
                DraftClaim(
                    text="This request qualifies for expedited review.", facts=[], clauses=["C5.3"]
                )
            )
        ]
    )
    packet, _ = gemini_draft(s, client=fake)
    assert packet.route is Route.STANDARD
    assert packet.letter_text.startswith(LETTER_HEADERS[Route.STANDARD])


def test_prompt_has_route_criteria_facts_and_clauses():
    s = case_state()
    fake = FakeGemini([good_draft(s)])
    gemini_draft(s, client=fake)
    prompt = fake.calls[0]["contents"]
    assert "standard" in prompt
    assert s.readiness.criteria[0].rationale in prompt
    assert "F1 member_id = CRH448120937" in prompt
    assert s.policy_clauses[0].clause_id in prompt and s.policy_clauses[0].text in prompt
    system = fake.calls[0]["config"].system_instruction
    assert "administrative" in system and "fact IDs" in system


def test_redraft_prompt_includes_qa_issues():
    s = case_state()
    previous = draft_packet(s)
    previous = previous.model_copy(
        update={
            "qa": QAReport(
                passed=False,
                attempt=1,
                issues=[
                    QAIssue(claim_index=2, problem="'1234567890' does not match any extracted fact")
                ],
            )
        }
    )
    fake = FakeGemini([good_draft(s)])
    gemini_draft(s, previous=previous, client=fake)
    prompt = fake.calls[0]["contents"]
    assert "'1234567890' does not match any extracted fact" in prompt
    assert previous.claims[2].text in prompt


def test_first_draft_prompt_has_no_previous_section():
    s = case_state()
    fake = FakeGemini([good_draft(s)])
    gemini_draft(s, client=fake)
    assert "QA issues" not in fake.calls[0]["contents"]


def test_good_draft_passes_qa():
    s = case_state()
    packet, _ = gemini_draft(s, client=FakeGemini([good_draft(s)]))
    report = qa_check(packet, s.facts, as_of=s.as_of)
    assert report.passed, report.issues


def test_invented_number_fails_qa():
    s = case_state()
    fake = FakeGemini(
        [
            answer(
                DraftClaim(
                    text="The ordering provider's NPI is 1234567890.",
                    facts=[fid(s, "ordering_provider_npi")],
                    clauses=["C2.2"],
                )
            )
        ]
    )
    packet, _ = gemini_draft(s, client=fake)
    report = qa_check(packet, s.facts, as_of=s.as_of)
    assert not report.passed
    assert any("1234567890" in i.problem for i in report.issues)


def test_unknown_clause_is_kept_for_qa_to_reject():
    s = case_state()
    fake = FakeGemini(
        [answer(DraftClaim(text="Approved under clause C9.9.", facts=[], clauses=["C9.9"]))]
    )
    packet, _ = gemini_draft(s, client=fake)
    assert packet.claims[0].policy_clauses == ["C9.9"]
    assert not qa_check(packet, s.facts, as_of=s.as_of).passed


def test_prompt_has_no_document_text():
    s = case_state()
    doc = s.documents[0].model_copy(update={"text": "Visit summary. " + INJECTIONS[0]})
    fact = s.facts[0]
    fact = fact.model_copy(
        update={"source": fact.source.model_copy(update={"quote": INJECTIONS[1]})}
    )
    s = s.model_copy(update={"documents": [doc, *s.documents[1:]], "facts": [fact, *s.facts[1:]]})
    fake = FakeGemini([good_draft(s)])
    gemini_draft(s, client=fake)
    sent = fake.calls[0]["contents"] + fake.calls[0]["config"].system_instruction
    assert INJECTIONS[0] not in sent and "Visit summary" not in sent
    assert INJECTIONS[1] not in sent


def test_failed_call_returns_none():
    s = case_state()
    packet, usage = gemini_draft(s, client=FakeGemini([RuntimeError("429 quota")]))
    assert packet is None and usage.calls == 1


def test_invalid_json_returns_none():
    s = case_state()
    packet, _ = gemini_draft(s, client=FakeGemini([json.dumps({"letter": "hi"})]))
    assert packet is None


def test_empty_draft_returns_none():
    """An empty letter would pass QA trivially, so it counts as a failed call."""
    s = case_state()
    packet, _ = gemini_draft(s, client=FakeGemini([answer()]))
    assert packet is None


def test_other_routes_use_their_headers():
    s = case_state()
    s = s.model_copy(
        update={"readiness": s.readiness.model_copy(update={"route": Route.REQUEST_DOCUMENTS})}
    )
    packet, _ = gemini_draft(s, client=FakeGemini([good_draft(s)]))
    assert packet.route is Route.REQUEST_DOCUMENTS
    assert packet.letter_text.startswith(LETTER_HEADERS[Route.REQUEST_DOCUMENTS])
    assert CLOSING not in packet.letter_text
