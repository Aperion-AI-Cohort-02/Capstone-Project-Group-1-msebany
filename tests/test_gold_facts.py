from pathlib import Path

from priorauth.evaluation.gold import expected_facts

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def _by(facts, name):
    return {f.source.file: f.value for f in facts if f.name == name}


def test_facts_in_missing_documents_are_not_expected():
    # case_008 has no insurance card: coverage dates and plan type appear nowhere.
    facts = expected_facts(CASES / "case_008")
    names = {f.name for f in facts}
    assert {"coverage_start", "coverage_end", "plan_type"}.isdisjoint(names)
    assert "member_id" in names  # still on the referral


def test_note_overrides_give_the_value_written_in_the_note():
    # case_003: the note and the therapy record disagree on the start date (C4.4).
    starts = _by(expected_facts(CASES / "case_003"), "therapy_start_date")
    note = next(v for f, v in starts.items() if f.startswith("clinical_note"))
    assert note == "2026-08-10" and starts["therapy_record.pdf"] == "2026-09-03"


def test_every_expected_fact_cites_its_source_line():
    for f in expected_facts(CASES / "case_001"):
        assert f.source.line is not None and f.source.quote
