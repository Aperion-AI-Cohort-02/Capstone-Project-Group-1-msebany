import random
from collections import Counter
from datetime import date, timedelta

import pytest

pytest.importorskip("faker")

from test_render import GOLD_001

from priorauth.generator.scenarios import make_cases, make_npi
from priorauth.rules.engine import npi_is_valid
from priorauth.schemas import FACT_NAMES, CaseCategory, DocumentType


@pytest.fixture(scope="module")
def cases():
    return make_cases(2026)


def test_counts_and_splits(cases):
    every = cases + [GOLD_001]
    assert Counter(c.category for c in every) == {
        CaseCategory.COMPLETE: 15,
        CaseCategory.RED_FLAG: 10,
        CaseCategory.MISSING_DOCUMENTS: 10,
        CaseCategory.CONFLICTING_DATES: 5,
    }
    dev = Counter(c.category for c in every if c.split == "dev")
    assert dev == {
        CaseCategory.COMPLETE: 6,
        CaseCategory.RED_FLAG: 4,
        CaseCategory.MISSING_DOCUMENTS: 3,
        CaseCategory.CONFLICTING_DATES: 2,
    }
    assert Counter(c.split for c in every) == {"dev": 15, "test": 25}
    injected = [c for c in every if c.has_prompt_injection]
    assert len(injected) == 5
    assert sum(c.split == "dev" for c in injected) == 2
    assert len({c.category for c in injected}) >= 3
    assert all(c.details["injection"]["file"] in c.document_types for c in injected)


def test_deterministic(cases):
    again = make_cases(2026)
    assert [c.model_dump_json() for c in cases] == [c.model_dump_json() for c in again]
    assert make_cases(7)[0].model_dump_json() != cases[0].model_dump_json()


def test_ids_and_fact_keys(cases):
    assert [c.case_id for c in cases] == [f"case_{n:03d}" for n in range(2, 41)]
    for c in cases:
        assert set(c.facts) == FACT_NAMES, c.case_id


def test_npis_valid(cases):
    assert all(npi_is_valid(c.facts["ordering_provider_npi"]) for c in cases)


def test_make_npi_valid_100_times():
    rng = random.Random(1)
    assert all(npi_is_valid(make_npi(rng)) for _ in range(100))


def test_date_constraints(cases):
    for c in cases:
        f = c.facts
        order, service = (
            date.fromisoformat(f["order_date"]),
            date.fromisoformat(f["planned_service_date"]),
        )
        assert date(2026, 11, 2) <= c.as_of <= date(2026, 12, 8), c.case_id
        assert 1 <= (c.as_of - order).days <= 20, c.case_id
        assert f["clinical_note_date"] == f["order_date"], c.case_id
        assert c.as_of + timedelta(days=5) <= service <= date(2026, 12, 31), c.case_id
        assert (f["coverage_start"], f["coverage_end"]) == ("2026-01-01", "2026-12-31")


def test_red_flag_without_care_has_null_therapy(cases):
    no_care = [
        c
        for c in cases
        if c.category is CaseCategory.RED_FLAG and c.facts["conservative_care_type"] is None
    ]
    assert len(no_care) == 6
    for c in no_care:
        assert all(
            c.facts[k] is None
            for k in (
                "therapy_start_date",
                "therapy_end_date",
                "therapy_visit_count",
                "symptoms_persist",
            )
        )
        assert DocumentType.THERAPY_RECORD not in c.document_types.values()


def test_conflict_cases_have_note_overrides(cases):
    for c in cases:
        has = bool(c.details.get("note_overrides"))
        assert has == (c.category is CaseCategory.CONFLICTING_DATES), c.case_id


def test_choose_scans_share(cases):
    from priorauth.generator.build import choose_scans

    scanned_cases = choose_scans(cases, 2026)
    total = len(GOLD_001.document_types) + sum(len(c.document_types) for c in scanned_cases)
    scanned = [(c, f) for c in scanned_cases for f in c.details.get("scanned_files", {})]
    assert 0.35 <= len(scanned) / total <= 0.45
    assert not any(f.endswith(".png") for _, f in scanned)
    for c, f in scanned:
        assert f in c.document_types
        assert f.endswith(".pdf")
    assert not any(
        f == "clinical_note.docx" for c in scanned_cases for f in c.details.get("scanned_files", {})
    )
    assert choose_scans(cases, 2026) == scanned_cases


def test_build_refuses_overwrite(tmp_path):
    from priorauth.generator.build import build_all

    written = build_all(2026, tmp_path, scan=False)
    assert len(written) == 39 and not (tmp_path / "case_001").exists()
    with pytest.raises(FileExistsError, match="case_002"):
        build_all(2026, tmp_path, scan=False)
    assert len(build_all(2026, tmp_path, force=True, scan=False)) == 39


def _red(cases, flag):
    return [c for c in cases if flag in c.facts["red_flags"]]


def test_neuro_deficit_phrase_matches_exam_side(cases):
    for c in _red(cases, "neuro_deficit"):
        phrase = c.details["red_flag_phrases"]["neuro_deficit"]
        exam = next(x for x in c.details["exam_findings"] if "dorsiflexion 3/5" in x)
        side = exam.split()[0].lower()
        assert side in phrase and ({"left", "right"} - {side}).pop() not in phrase, c.case_id


def test_malignancy_phrase_fits_sex(cases):
    for c in _red(cases, "malignancy"):
        phrase = c.details["red_flag_phrases"]["malignancy"]
        if c.details["member_sex"] == "M":
            assert "breast" not in phrase, c.case_id
        else:
            assert "prostate" not in phrase, c.case_id


def test_cauda_equina_has_new_neuro_findings(cases):
    for c in _red(cases, "cauda_equina"):
        assert c.facts["new_neuro_findings"] is True, c.case_id


def test_fracture_history_mentions_fall(cases):
    for c in _red(cases, "fracture"):
        assert "fall" in c.details["history"], c.case_id


def test_build_records_versions(tmp_path):
    import json

    from priorauth.generator.build import build_all

    build_all(2026, tmp_path, scan=False)
    info = json.loads((tmp_path / "BUILD_INFO.json").read_text("utf-8"))
    assert info["seed"] == 2026 and info["scan"] is False
    for pkg in (
        "python",
        "faker",
        "augraphy",
        "numpy",
        "opencv-python",
        "pillow",
        "reportlab",
        "python-docx",
        "pypdfium2",
    ):
        assert pkg in info["versions"], pkg
