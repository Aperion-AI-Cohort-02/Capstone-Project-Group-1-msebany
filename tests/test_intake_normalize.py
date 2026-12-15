import pytest

from priorauth.intake.normalize import (
    find_dates,
    label_value,
    normalize,
    parse_cpt,
    parse_date,
    parse_icd10,
    parse_npi,
    valid_member_id,
    value_on_line,
)


@pytest.mark.parametrize(
    "raw,iso",
    [
        ("Date of visit: 10/25/2026", "2026-10-25"),
        ("1O/25/2O26", "2026-10-25"),
        ("10/25/2O26", "2026-10-25"),
        ("l0/O2/2026", "2026-10-02"),
        ("13/45/2026", None),
        ("02/30/2026", None),
        ("01/01/1850", None),
        ("no date here", None),
        ("Prior authorization: 1-800-555-0199", None),
    ],
)
def test_parse_date(raw, iso):
    assert parse_date(raw) == iso


def test_find_dates_in_order():
    assert find_dates("from 10/02/2026 to 10/18/2026 (9 visits)") == ["2026-10-02", "2026-10-18"]


def test_parse_npi_rejects_bad_check_digit():
    assert parse_npi("Ordering provider: Heather Hughes, MD   NPI: 2122838016") == "2122838016"
    assert parse_npi("NPI: 2122838017") is None
    assert parse_npi("NPI: 21228380l6") == "2122838016"


def test_member_id_and_cpt():
    assert valid_member_id("CRH015427321") and not valid_member_id("CRH01542732")
    assert parse_cpt("Requested study: MRI lumbar spine without contrast (CPT 72148)") == "72148"
    assert parse_cpt("no code") is None


def test_label_value_fuzzy():
    assert label_value("Date of vlsit: 10/25/2026", "Date of visit") == "10/25/2026"
    assert label_value("Plan of care: physical therapy", "Date of visit") is None
    assert label_value("no colon here", "Date of visit") is None


def test_parse_icd10():
    assert parse_icd10("Assessment: M51.16 Intervertebral disc; M48.O62 Spinal") == [
        "M51.16",
        "M48.062",
    ]
    assert parse_icd10("Plan: MRI lumbar spine") == []


@pytest.mark.parametrize(
    "name,raw,expected",
    [
        ("plan_type", "Medicare Advantage", (True, "medicare_advantage")),
        ("plan_type", "Commercial", (True, "commercial")),
        ("member_id", "CRH0154273Z1", (False, None)),
        ("member_id", "CRHO15427321", (True, "CRH015427321")),
        ("order_signed", "/s/ Heather Hughes, MD   Signed 10/25/2026", (True, True)),
        ("order_signed", "______________________", (True, False)),
        ("therapy_visit_count", "10/02/2026 to 10/18/2026 (9 visits).", (True, 9)),
        ("therapy_visit_count", "9", (True, 9)),
        ("conservative_care_type", "completed a chiropractic program from", (True, "chiropractic")),
        (
            "conservative_care_type",
            "a provider-directed home exercise program",
            (True, "home_exercise"),
        ),
        (
            "conservative_care_type",
            "physical therapy, 10/02/2026 to 10/18/2026",
            (True, "physical_therapy"),
        ),
        ("prior_lumbar_mri_date", "no prior MRI of the lumbar spine.", (True, None)),
        ("prior_lumbar_mri_date", "MRI lumbar spine on 03/14/2026.", (True, "2026-03-14")),
        ("red_flags", "none identified.", (True, [])),
        ("red_flags", "new urinary retention and saddle anesthesia.", (True, ["cauda_equina"])),
        ("new_neuro_findings", "yes.", (True, True)),
        ("new_neuro_findings", "none.", (True, False)),
        ("surgery_planned", "not planned at this time.", (True, False)),
        ("surgery_planned", "planned; MRI needed for surgical planning.", (True, True)),
        ("symptoms_persist", "Little change in pain; function slightly improved.", (True, True)),
        ("symptoms_persist", "Pain resolved.", (False, None)),
        ("ordering_provider_name", "Heather Hughes. MD", (True, "Heather Hughes, MD")),
        ("icd10_codes", "M51.16 Intervertebral disc disorders", (True, ["M51.16"])),
        ("order_date", "13/45/2026", (False, None)),
    ],
)
def test_normalize(name, raw, expected):
    assert normalize(name, raw) == expected


def test_value_on_line_rejects_invented():
    assert value_on_line("order_date", "2026-10-25", "Date of order: 10/25/2026", ocr=False)
    assert not value_on_line("order_date", "2026-10-26", "Date of order: 10/25/2026", ocr=False)
    assert not value_on_line("member_id", "CRH999999999", "Member ID: CRH015427321", ocr=False)


def test_value_on_line_fuzzy_on_ocr():
    assert value_on_line("member_id", "CRH015427321", "Member lD: CRH0154273Z1", ocr=True)
    assert not value_on_line("member_id", "CRH015427321", "Member lD: CRH0154273Z1", ocr=False)


def test_value_on_line_keyword_facts():
    assert value_on_line("red_flags", [], "Red flags: none identified.", ocr=False)
    assert not value_on_line(
        "red_flags", ["cauda_equina"], "Red flags: none identified.", ocr=False
    )
    assert value_on_line("surgery_planned", False, "Surgery: not planned at this time.", ocr=False)
    assert value_on_line(
        "prior_lumbar_mri_date", None, "Prior imaging: no prior MRI of the lumbar spine.", ocr=False
    )


@pytest.mark.parametrize(
    "name,raw,expected",
    [
        ("member_id", "Member ID: GRHO1 5427321 |", (True, "CRH015427321")),
        ("member_name", "Anthony Alexander . t", (True, "Anthony Alexander")),
    ],
)
def test_normalize_ocr_noise(name, raw, expected):
    assert normalize(name, raw) == expected
