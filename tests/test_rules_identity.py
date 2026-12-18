"""Cross-document member name and date-of-birth check (P-54, GAP-30) on variants of case_001.

The check only adds conflicts for the reviewer: statuses and the route never change."""

from conftest import AS_OF

from priorauth.rules.engine import assess
from priorauth.schemas import CriterionId as C

NOTE, CARD, ORDER = "clinical_note.docx", "insurance_card.png", "referral_order.pdf"


def _run(case):
    r = assess(case.facts, case.documents, AS_OF)
    return r, {c.criterion: c for c in r.criteria}


def _identity(result) -> list[str]:
    return [x for x in result.conflicts if x.startswith(("member_name", "member_dob"))]


def test_case_001_has_no_identity_conflict(case):
    _, by = _run(case)
    assert all(not _identity(c) for c in by.values())


def test_name_mismatch_is_a_conflict_on_c1_and_c2(case):
    base, _ = _run(case)
    r, by = _run(case.set("member_name", "Dana Whitmore", only_file=CARD))
    [msg] = _identity(by[C.C1])
    assert "member_name" in msg and "'Dana Whitmore' (insurance_card.png)" in msg
    assert "'Dana Whitfield' (referral_order.pdf)" in msg
    assert _identity(by[C.C2]) == [msg]  # the order's name disagrees with the card
    assert all(not _identity(by[c]) for c in by if c not in (C.C1, C.C2))
    # A flag for the reviewer only: statuses and route are those of unmodified case_001.
    assert [(c.criterion, c.status) for c in r.criteria] == [
        (c.criterion, c.status) for c in base.criteria
    ]
    assert r.route is base.route


def test_dob_mismatch_is_a_conflict(case):
    _, by = _run(case.set("member_dob", "1971-08-14", only_file=NOTE))
    [msg] = _identity(by[C.C1])
    assert msg.startswith("member_dob") and "'1971-08-14' (clinical_note.docx)" in msg
    assert "'1971-04-18' (referral_order.pdf)" in msg


def test_name_and_dob_mismatch_give_two_conflicts(case):
    case.set("member_name", "Diana Whitfield", only_file=NOTE)
    _, by = _run(case.set("member_dob", "1971-04-19", only_file=ORDER))
    assert [m.split()[0] for m in _identity(by[C.C1])] == ["member_name", "member_dob"]


def test_mismatch_without_the_order_stays_on_c1(case):
    # The order has no name or DOB line: the note and card disagree with each other only.
    case.facts = [
        f
        for f in case.facts
        if not (f.source.file == ORDER and f.name in ("member_name", "member_dob"))
    ]
    _, by = _run(case.set("member_name", "Dana Whitmore", only_file=CARD))
    assert _identity(by[C.C1])
    assert not _identity(by[C.C2])


def test_case_punctuation_and_middle_initial_are_not_conflicts(case):
    case.set("member_name", "DANA  whitfield.", only_file=NOTE)
    _, by = _run(case.set("member_name", "Dana M. Whitfield", only_file=CARD))
    assert not _identity(by[C.C1])


def test_unreadable_dob_is_compared_as_text(case):
    # OCR can leave a value that is not a date; the check must not crash on it.
    _, by = _run(case.set("member_dob", "04/18/197l", only_file=ORDER))
    assert "'04/18/197l' (referral_order.pdf)" in _identity(by[C.C1])[0]
