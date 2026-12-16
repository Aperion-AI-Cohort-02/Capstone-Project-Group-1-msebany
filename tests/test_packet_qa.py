import pytest
from conftest import AS_OF

from priorauth.agents.packet import CLOSING, LETTER_HEADERS, draft_packet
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
    assert (
        "- Conservative care (criterion C4): Physical therapy is mentioned, but therapy "
        "records are missing.\n"
    ) in letter
    assert "Please send the following documents:\n- Therapy records\n" in letter


def test_conflict_is_mentioned_in_letter(case):
    case.set("therapy_start_date", "2026-10-01", only_file="clinical_note.docx")
    letter = draft_packet(state_for(case)).letter_text
    assert "therapy records are used" in letter
    assert "09/15/2026" in letter  # therapy-record date, not the note's


VARIANTS = ["complete", "red_flag", "missing", "conflict"]


def _variant(case, variant):
    if variant in ("red_flag", "missing"):
        case.drop_doc(DocumentType.THERAPY_RECORD)
    if variant == "red_flag":
        case.set("red_flags", ["neuro_deficit"])
    if variant == "conflict":
        case.set("therapy_start_date", "2026-10-01", only_file="clinical_note.docx")
    return state_for(case)


@pytest.mark.parametrize("variant", VARIANTS)
def test_letter_has_cover_letter_frame(case, variant):
    s = _variant(case, variant)
    p = draft_packet(s)
    letter = p.letter_text
    assert letter.startswith(LETTER_HEADERS[p.route] + f"\nDate: {AS_OF.strftime('%m/%d/%Y')}\n")
    payer = p.route in (Route.STANDARD, Route.EXPEDITED)
    greeting = "\n\nDear Utilization Management Reviewer,\n\n" if payer else "\n\nHello,\n\n"
    assert greeting in letter
    if payer:
        assert "\n\nSincerely,\nPrior Authorization Staff" in letter
        assert letter.rstrip().endswith(CLOSING)
    else:
        assert letter.rstrip().endswith("Thank you,\nPrior Authorization Staff")
        assert CLOSING not in letter
    # Re and Member lines come before the greeting.
    assert letter.index("Re: ") < letter.index("Member: ") < letter.index(greeting)


@pytest.mark.parametrize("variant", VARIANTS)
def test_letter_has_no_raw_codes_or_debug_wording(case, variant):
    letter = draft_packet(_variant(case, variant)).letter_text
    attachments = {d.file for d in case.documents}
    for line in letter.splitlines():
        if line.removeprefix("- ") in attachments:
            continue  # file names may contain "_"
        assert "_" not in line, line  # no enum values such as neuro_deficit
    for debug in ("Criterion C", "needs attention", "Enclosed:", "None", "unknown"):
        assert debug not in letter


def test_standard_letter_lists_each_attachment_on_its_own_line(case):
    p = draft_packet(state_for(case))
    assert p.attachments
    assert "The following documents are enclosed:\n" in p.letter_text
    for f in p.attachments:
        assert f"\n- {f}\n" in p.letter_text


def test_expedited_request_is_stated_in_the_re_line(case):
    case.drop_doc(DocumentType.THERAPY_RECORD).set("red_flags", ["cauda_equina"])
    p = draft_packet(state_for(case))
    assert p.claims[0].text.startswith("Re: Expedited prior authorization request")
    assert "C5.3" in p.claims[0].policy_clauses


def test_request_letter_does_not_repeat_missing_documents_as_an_open_item(case):
    case.drop_doc(DocumentType.THERAPY_RECORD)
    letter = draft_packet(state_for(case)).letter_text
    assert "(criterion C7)" not in letter
    assert letter.count("Therapy records") == 1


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
