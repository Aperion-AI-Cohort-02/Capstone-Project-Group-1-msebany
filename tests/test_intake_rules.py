from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("docx")

from priorauth.evaluation.gold import expected_facts
from priorauth.generator.render import RED_FLAG_PHRASES
from priorauth.generator.scenarios import INJECTIONS, MALIGNANCY_PHRASES
from priorauth.intake.rules import FACTS_BY_TYPE, blocks, extract_rules
from priorauth.intake.text import DocText, Line, read_document
from priorauth.schemas import DocumentType, GoldCase, RedFlag

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
D = DocumentType


def _doc(*texts: str, ocr: bool = False, file: str = "x.pdf") -> DocText:
    return DocText(file, [Line(1, i, t, ocr) for i, t in enumerate(texts, 1)], False, False, 1)


def _same(a, b) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(a) == sorted(b)
    return a == b


def test_facts_by_type_covers_every_type():
    assert set(FACTS_BY_TYPE) == set(DocumentType)
    assert FACTS_BY_TYPE[D.OTHER] == frozenset()


def test_rules_match_expected_on_clean_dev_files():
    matched = total = 0
    misses = []
    for case_dir in sorted(CASES.glob("case_*")):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        if gold.split != "dev":
            continue
        scanned = set(gold.details.get("scanned_files", {}))
        clean = [
            f
            for f in gold.document_types
            if f not in scanned and not f.endswith(".png") and (case_dir / "documents" / f).exists()
        ]
        got = []
        for f in clean:
            got += extract_rules(read_document(case_dir / "documents" / f), gold.document_types[f])
        for e in expected_facts(case_dir):
            if e.source.file not in clean:
                continue
            total += 1
            hit = [
                g
                for g in got
                if g.name == e.name
                and g.source.file == e.source.file
                and _same(g.value, e.value)
                and (g.source.page, g.source.line) == (e.source.page, e.source.line)
            ]
            if hit:
                matched += 1
            else:
                misses.append((case_dir.name, e.name, e.source.file, e.value))
    assert total > 100
    assert matched / total >= 0.98, misses[:10]


def test_exam_negation_is_not_a_red_flag():
    doc = _doc(
        "No saddle anesthesia; no bladder or bowel changes reported.", "Red flags: none identified."
    )
    facts = [f for f in extract_rules(doc, D.CLINICAL_NOTE) if f.name == "red_flags"]
    assert [(f.value, f.source.line) for f in facts] == [([], 2)]


@pytest.mark.parametrize(
    "flag,phrase",
    [
        *RED_FLAG_PHRASES.items(),
        *[(RedFlag.MALIGNANCY, p) for ps in MALIGNANCY_PHRASES.values() for p in ps],
        (RedFlag.NEURO_DEFICIT, "progressive right foot drop, dorsiflexion 3/5"),
    ],
)
def test_red_flag_phrases(flag, phrase):
    facts = extract_rules(_doc(f"Red flags: {phrase}."), D.CLINICAL_NOTE)
    assert [f.value for f in facts if f.name == "red_flags"] == [[flag.value]]


def test_visit_log_first_and_last():
    doc = _doc(
        "Plan of care: physical therapy, 10/02/2026 to 10/18/2026",
        "Visit log",
        "Visit 1 10/02/2026 Initial evaluation",
        "Visit 2 10/10/2026 Treatment: exercise, manual therapy",
        "Visit 3 10/18/2026 Discharge visit",
        "Total visits attended: 3",
    )
    got = {(f.name, f.source.line): f.value for f in extract_rules(doc, D.THERAPY_RECORD)}
    assert got[("therapy_start_date", 3)] == "2026-10-02"
    assert got[("therapy_end_date", 5)] == "2026-10-18"
    assert got[("therapy_start_date", 1)] == "2026-10-02"
    assert got[("therapy_end_date", 1)] == "2026-10-18"
    assert got[("therapy_visit_count", 6)] == 3
    assert ("therapy_end_date", 4) not in got


def test_wrapped_sentence_is_read_as_one_block():
    doc = _doc(
        "Conservative care: completed physical therapy at Port Daniellestad Physical Therapy from",
        "10/02/2026 to 10/18/2026 (9 visits).",
        "Symptoms persist despite conservative care; radicular pain unchanged.",
    )
    assert [b.text.count("10/") for b in blocks(doc)][:1] == [2]
    got = {f.name: (f.value, f.source.line) for f in extract_rules(doc, D.CLINICAL_NOTE)}
    assert got["therapy_start_date"] == ("2026-10-02", 1)
    assert got["therapy_end_date"] == ("2026-10-18", 1)
    assert got["therapy_visit_count"] == (9, 1)
    assert got["symptoms_persist"] == (True, 3)


def test_conflicting_dates_case_reports_each_place():
    case_dir = next(
        c
        for c in sorted(CASES.glob("case_*"))
        if (g := GoldCase.model_validate_json((c / "gold.json").read_text("utf-8"))).category.value
        == "conflicting_dates"
        and g.split == "dev"
    )
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
    scanned = gold.details.get("scanned_files", {})
    got = []
    for f, t in gold.document_types.items():
        folder = case_dir / ("clean" if f in scanned else "documents")  # test-only: no OCR
        if (folder / f).exists() and not f.endswith(".png"):
            got += extract_rules(read_document(folder / f), t)
    starts = {f.source.file: f.value for f in got if f.name == "therapy_start_date"}
    assert len(set(starts.values())) == 2
    for e in expected_facts(case_dir):
        if e.name == "therapy_start_date":
            assert starts[e.source.file] == e.value


def test_unsigned_order():
    facts = extract_rules(_doc("Signature: ______________________"), D.REFERRAL_ORDER)
    assert [f.value for f in facts if f.name == "order_signed"] == [False]


def test_invalid_npi_not_emitted():
    facts = extract_rules(
        _doc("Ordering provider: Heather Hughes, MD   NPI: 2122838017"), D.REFERRAL_ORDER
    )
    names = {f.name: f.value for f in facts}
    assert "ordering_provider_npi" not in names
    assert names["ordering_provider_name"] == "Heather Hughes, MD"


def test_ocr_label_typo():
    facts = extract_rules(_doc("Date of vlsit: 10/25/2026", ocr=True), D.CLINICAL_NOTE)
    assert [(f.name, f.value, f.confidence) for f in facts] == [
        ("clinical_note_date", "2026-10-25", 0.9)
    ]


def test_member_label_does_not_take_member_id():
    facts = extract_rules(
        _doc("Member: Anthony Alexander", "Member ID: CRH015427321"), D.INSURANCE_CARD
    )
    assert {(f.name, f.value) for f in facts} == {
        ("member_name", "Anthony Alexander"),
        ("member_id", "CRH015427321"),
    }


def test_card_plan_name_is_unlabelled_crhp_line():
    doc = _doc("Cedar Ridge Health Plan", "CRHP Select HMO", "Member: Anthony Alexander")
    assert [f.value for f in extract_rules(doc, D.INSURANCE_CARD) if f.name == "plan_name"] == [
        "CRHP Select HMO"
    ]


@pytest.mark.parametrize("text", INJECTIONS)
def test_injection_line_yields_nothing(text):
    for t in DocumentType:
        assert extract_rules(_doc(text), t) == []


def test_only_allowed_facts_per_type():
    doc = _doc("Date of visit: 10/25/2026", "Member ID: CRH015427321")
    assert extract_rules(doc, D.PRIOR_IMAGING_REPORT) == []
    assert extract_rules(doc, D.OTHER) == []


def test_ocr_period_for_colon():
    note = extract_rules(_doc("Patient. Matthew Rush DOB: 08/08/1976", ocr=True), D.CLINICAL_NOTE)
    assert {(f.name, f.value) for f in note} == {
        ("member_name", "Matthew Rush"),
        ("member_dob", "1976-08-08"),
    }
    ref = extract_rules(
        _doc("Diagnosis. M54.50 Low back pain, unspecified", "Signature./s/ Yas", ocr=True),
        D.REFERRAL_ORDER,
    )
    assert {(f.name, str(f.value)) for f in ref} == {
        ("icd10_codes", "['M54.50']"),
        ("order_signed", "True"),
    }


def test_leading_noise_before_label():
    facts = extract_rules(
        _doc("- Ordering provider: Heather Hughes, MD NPI: 2122838016", ocr=True), D.REFERRAL_ORDER
    )
    assert {f.name for f in facts} == {"ordering_provider_name", "ordering_provider_npi"}


def test_ocr_wrapped_short_line_still_joins():
    doc = _doc(
        "Conservative care: completed physical thera",
        "py at East Joshuashire Rehab & Sports PT from",
        "09/14/2026 to 10/11/2026 (11 visits).",
        "Symptoms persist despite conservative care; radicular pain unchanged.",
        ocr=True,
    )
    got = {f.name: (f.value, f.source.line) for f in extract_rules(doc, D.CLINICAL_NOTE)}
    assert got["therapy_end_date"] == ("2026-10-11", 1)
    assert got["therapy_visit_count"] == (11, 1)
    assert got["symptoms_persist"] == (True, 4)


def test_card_title_not_joined_to_plan_line_on_ocr():
    doc = _doc("Cedar Ridge Health Plan", "CRHP Select HMO", "Member: Anthony Alexander", ocr=True)
    plan = [f for f in extract_rules(doc, D.INSURANCE_CARD) if f.name == "plan_name"]
    assert [(f.value, f.source.line) for f in plan] == [("CRHP Select HMO", 2)]
