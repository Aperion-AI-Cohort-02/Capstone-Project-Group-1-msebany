from datetime import date

import pytest
from pydantic import ValidationError

from priorauth.schemas import (
    CaseState,
    CriterionId,
    CriterionResult,
    CriterionStatus,
    DocumentType,
    Fact,
    GoldCase,
    Readiness,
    Route,
    SourceRef,
)


def _all_met() -> list[CriterionResult]:
    out = []
    for c in CriterionId:
        status = CriterionStatus.NOT_APPLICABLE if c is CriterionId.C5 else CriterionStatus.MET
        out.append(CriterionResult(criterion=c, status=status, rationale="test"))
    return out


def test_fact_requires_known_name():
    src = SourceRef(file="referral.pdf", page=1, line=4)
    Fact(name="ordering_provider_npi", value="1234567893", source=src)
    with pytest.raises(ValidationError):
        Fact(name="npi_typo", value="1234567893", source=src)


def test_source_label():
    assert SourceRef(file="note.docx", page=2, line=7).label() == "note.docx, p.2, line 7"


def test_exception_status_only_on_c4():
    CriterionResult(
        criterion=CriterionId.C4, status=CriterionStatus.EXCEPTION_APPLIES, rationale="red flag"
    )
    with pytest.raises(ValidationError):
        CriterionResult(
            criterion=CriterionId.C3, status=CriterionStatus.EXCEPTION_APPLIES, rationale="x"
        )


def test_readiness_needs_all_seven_criteria():
    r = Readiness(criteria=_all_met(), route=Route.STANDARD)
    assert r.status_of(CriterionId.C4) is CriterionStatus.MET
    with pytest.raises(ValidationError):
        Readiness(criteria=_all_met()[:6], route=Route.STANDARD)


def test_unknown_fields_rejected():
    with pytest.raises(ValidationError):
        SourceRef(file="a.pdf", pg=1)


def test_case_state_round_trips_json():
    state = CaseState(case_id="case_001", case_dir="data/cases/case_001")
    state.facts.append(Fact(name="cpt_code", value="72148", source=SourceRef(file="referral.pdf")))
    again = CaseState.model_validate_json(state.model_dump_json())
    assert again == state
    assert again.facts_named("cpt_code")[0].value == "72148"


def test_gold_case_validates():
    gold = GoldCase(
        case_id="case_001",
        category="complete",
        split="dev",
        as_of=date(2026, 12, 1),
        facts={"cpt_code": "72148", "icd10_codes": ["M54.16"]},
        document_types={"referral.pdf": DocumentType.REFERRAL_ORDER},
        criteria={c: CriterionStatus.MET for c in CriterionId}
        | {CriterionId.C5: CriterionStatus.NOT_APPLICABLE},
        route=Route.STANDARD,
    )
    assert gold.route is Route.STANDARD
    with pytest.raises(ValidationError):
        GoldCase(**(gold.model_dump() | {"facts": {"bogus": 1}}))
