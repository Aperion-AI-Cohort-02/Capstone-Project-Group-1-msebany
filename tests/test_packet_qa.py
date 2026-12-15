import pytest
from conftest import AS_OF

from priorauth.agents.packet import draft_packet
from priorauth.agents.qa import qa_check
from priorauth.rules.engine import assess
from priorauth.schemas import CaseState, DocumentType, LetterClaim, Route, SourceRef


def state_for(case) -> CaseState:
    s = CaseState(
        case_id="t", case_dir="x", as_of=AS_OF, documents=case.documents, facts=case.facts
    )
    s.readiness = assess(case.facts, case.documents, AS_OF)
    return s


def with_claim(packet, claim: LetterClaim):
    return packet.model_copy(
        update={
            "claims": [*packet.claims, claim],
            "letter_text": packet.letter_text + "\n" + claim.text,
        }
    )


@pytest.mark.parametrize("variant", ["complete", "red_flag", "missing", "not_eligible", "conflict"])
def test_drafted_letters_pass_qa(case, variant):
    if variant == "red_flag":
        case.drop_doc(DocumentType.THERAPY_RECORD).set("red_flags", ["neuro_deficit"])
    elif variant == "missing":
        case.drop_doc(DocumentType.THERAPY_RECORD)
    elif variant == "not_eligible":
        case.set("prior_lumbar_mri_date", "2026-06-01")
    elif variant == "conflict":
        case.set("therapy_start_date", "2026-10-01", only_file="clinical_note.docx")
    s = state_for(case)
    packet = draft_packet(s)
    report = qa_check(packet, s.facts, as_of=s.as_of)
    assert report.passed, report.issues
    expected = {
        "complete": Route.STANDARD,
        "red_flag": Route.EXPEDITED,
        "missing": Route.REQUEST_DOCUMENTS,
        "not_eligible": Route.NOT_ELIGIBLE,
        "conflict": Route.STANDARD,
    }[variant]
    assert packet.route is expected


def test_expedited_letter_asks_for_expedited_review(case):
    case.drop_doc(DocumentType.THERAPY_RECORD).set("red_flags", ["cauda_equina"])
    assert "expedited review" in draft_packet(state_for(case)).letter_text


def test_red_flag_sentence_reads_naturally(case):
    case.drop_doc(DocumentType.THERAPY_RECORD).set("red_flags", ["neuro_deficit"])
    letter = draft_packet(state_for(case)).letter_text
    assert (
        "The clinical note documents a progressive or severe neurologic deficit, a red "
        "flag under the policy, so the conservative-care requirement is waived."
    ) in letter
    assert "Red flags documented" not in letter and "neuro_deficit" not in letter


def test_request_documents_sentences_read_naturally(case):
    case.drop_doc(DocumentType.THERAPY_RECORD)
    letter = draft_packet(state_for(case)).letter_text
    assert "Criterion C4 (conservative care) needs attention. " in letter
    assert "Please provide the therapy records." in letter


def test_conflict_is_mentioned_in_letter(case):
    case.set("therapy_start_date", "2026-10-01", only_file="clinical_note.docx")
    letter = draft_packet(state_for(case)).letter_text
    assert "therapy records are used" in letter
    assert "09/15/2026" in letter  # therapy-record date, not the note's


# Seeded unsupported claims: QA must catch every one (proposal target: 100%).


def _good(case):
    s = state_for(case)
    return s, draft_packet(s)


def test_qa_catches_unknown_clause(case):
    s, p = _good(case)
    bad = with_claim(p, LetterClaim(text="Coverage is guaranteed.", policy_clauses=["C9.9"]))
    assert not qa_check(bad, s.facts).passed


def test_qa_catches_invented_date(case):
    s, p = _good(case)
    claim = LetterClaim(text="Therapy began on 03/02/2026.", policy_clauses=["C4.1"])
    report = qa_check(with_claim(p, claim), s.facts)
    assert not report.passed
    assert "03/02/2026" in report.issues[0].problem


def test_qa_catches_invented_diagnosis_code(case):
    s, p = _good(case)
    claim = LetterClaim(text="The diagnosis is M51.17.", policy_clauses=["C3.1"])
    assert not qa_check(with_claim(p, claim), s.facts).passed


def test_qa_catches_invented_source(case):
    s, p = _good(case)
    claim = LetterClaim(
        text="Symptoms persist.", fact_sources=[SourceRef(file="clinical_note.docx", line=500)]
    )
    assert not qa_check(with_claim(p, claim), s.facts).passed


def test_qa_catches_unsupported_claim(case):
    s, p = _good(case)
    assert not qa_check(
        with_claim(p, LetterClaim(text="The patient needs surgery.")), s.facts
    ).passed


def test_qa_catches_claim_missing_from_letter(case):
    s, p = _good(case)
    bad = p.model_copy(
        update={"claims": [*p.claims, LetterClaim(text="Hidden.", policy_clauses=["C1.1"])]}
    )
    assert not qa_check(bad, s.facts).passed
