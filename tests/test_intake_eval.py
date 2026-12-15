from pathlib import Path

import pytest
from conftest import CASE_001, Case

from priorauth.evaluation.intake_eval import main, score_case, summarize, values_equal
from priorauth.intake.oracle import oracle_intake
from priorauth.intake.tool import IntakeStats

SUMMARY_KEYS = {
    "cases",
    "fact_accuracy",
    "citation_accuracy",
    "doc_type_accuracy",
    "route_agreement",
    "criterion_agreement",
    "by_fact",
    "by_kind",
    "by_doc_type",
    "injection_cited_cases",
    "extra_facts",
    "wrong",
    "tokens",
    "seconds",
}


def test_values_equal_lists():
    assert values_equal(["M51.16", "M54.16"], ["M54.16", "M51.16"])
    assert values_equal(None, None)
    assert not values_equal("2026-10-25", "2026-10-26")
    assert not values_equal([], None)


def test_oracle_scores_perfect():
    documents, facts = oracle_intake(CASE_001 / "documents")
    score = score_case(CASE_001, documents, facts)
    assert score.facts and all(r.value_ok and r.cite_ok for r in score.facts)
    assert score.route_got == score.route_expected
    assert all(score.doc_type_ok.values()) and all(score.criteria_ok.values())
    assert score.extra == [] and not score.injection_cited


def test_wrong_value_and_wrong_line_counted():
    case = Case()
    target = next(f for f in case.facts if f.name == "order_date")
    case.set("order_date", "2026-01-01")
    shifted = next(
        f for f in case.facts if f.name == "member_dob" and f.source.file == "referral_order.pdf"
    )
    case.facts = [
        f.model_copy(update={"source": f.source.model_copy(update={"line": f.source.line + 3})})
        if f is shifted
        else f
        for f in case.facts
    ]
    score = score_case(CASE_001, case.documents, case.facts)
    by = {(r.name, r.file): r for r in score.facts}
    assert not by[("order_date", target.source.file)].value_ok
    dob = by[("member_dob", "referral_order.pdf")]
    assert dob.value_ok and not dob.cite_ok
    assert dob.kind == "clean"


def test_kinds():
    documents, facts = oracle_intake(CASE_001 / "documents")
    kinds = {r.file: r.kind for r in score_case(CASE_001, documents, facts).facts}
    assert kinds["insurance_card.png"] == "image" and kinds["referral_order.pdf"] == "clean"


def test_summary_keys():
    documents, facts = oracle_intake(CASE_001 / "documents")
    score = score_case(CASE_001, documents, facts)
    score.stats = IntakeStats(files=4)
    summary = summarize([score])
    assert set(summary) >= SUMMARY_KEYS
    assert summary["fact_accuracy"] == 1.0 and summary["route_agreement"] == 1.0


def test_test_split_guard(tmp_path):
    with pytest.raises(SystemExit) as exc:
        main(["--split", "test", "--no-llm", "--out", str(tmp_path)])
    assert exc.value.code != 0
    assert not list(Path(tmp_path).iterdir())
