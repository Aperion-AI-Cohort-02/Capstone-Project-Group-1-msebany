import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("pdfplumber")
pytest.importorskip("sklearn")

from conftest import AS_OF, CASE_001

from priorauth.agents.graph import build_graph
from priorauth.evaluation.e2e_eval import (
    SEEDED_KINDS,
    citation_validity,
    main,
    score_case,
    seeded_claims,
    summarize,
)
from priorauth.intake.oracle import oracle_intake
from priorauth.run import start
from priorauth.schemas import LetterClaim

SUMMARY_KEYS = {
    "cases",
    "route_accuracy",
    "criterion_accuracy",
    "missing_doc_recall",
    "qa_first_pass_rate",
    "qa_final_pass_rate",
    "mean_drafts",
    "citation_validity",
    "seeded_claims",
    "seeded_caught",
    "seeded_catch_rate",
    "writes_without_approval",
    "injection_cited_cases",
    "tokens",
    "seconds",
    "routes",
}


def _oracle_state(tmp_path):
    g = build_graph(intake_fn=oracle_intake, output_dir=tmp_path / "runs")
    _, s = start(g, CASE_001, AS_OF)
    return s


def test_seeded_claims_are_all_caught(tmp_path):
    s = _oracle_state(tmp_path)
    results = seeded_claims(s.packet, s.facts, as_of=s.as_of)
    assert [r["kind"] for r in results] == list(SEEDED_KINDS)
    assert len(results) == 5
    assert all(r["caught"] for r in results), results


def test_seeded_counting_is_not_trivial(tmp_path):
    """A supported claim appended the same way is NOT flagged, so 'caught' means something."""
    s = _oracle_state(tmp_path)
    good = s.packet.claims[0]
    control = LetterClaim(
        text="Supported restatement.",
        fact_sources=good.fact_sources,
        policy_clauses=good.policy_clauses,
    )
    results = seeded_claims(s.packet, s.facts, as_of=s.as_of, extra=[("control", control)])
    by = {r["kind"]: r for r in results}
    assert by["control"]["caught"] is False
    assert all(r["caught"] for k, r in by.items() if k != "control")


def test_citation_validity(tmp_path):
    s = _oracle_state(tmp_path)
    assert citation_validity(s.packet, s.facts, s.as_of) == (
        len(s.packet.claims),
        len(s.packet.claims),
    )
    bad = s.packet.model_copy(
        update={
            "claims": [
                *s.packet.claims,
                LetterClaim(text=s.packet.claims[0].text, policy_clauses=["C9.9"]),
            ]
        }
    )
    valid, total = citation_validity(bad, s.facts, s.as_of)
    assert (valid, total) == (len(s.packet.claims), len(s.packet.claims) + 1)


def test_score_case_oracle_is_perfect():
    score = score_case(CASE_001, intake="oracle")
    assert score["route_ok"] and score["criteria_ok"] == score["criteria_total"] == 7
    assert score["paused"] and score["qa_final_passed"]
    assert score["writes_without_approval"] == 0
    assert score["seeded_caught"] == score["seeded_total"] == 5
    assert not score["injection_cited"]


def test_summary_shape():
    summary = summarize([score_case(CASE_001, intake="oracle")])
    assert set(summary) >= SUMMARY_KEYS
    assert summary["route_accuracy"] == 1.0 and summary["seeded_catch_rate"] == 1.0
    assert summary["writes_without_approval"] == 0


def test_test_split_needs_flag(tmp_path):
    with pytest.raises(SystemExit):
        main(["--split", "test", "--out", str(tmp_path)])


def test_cli_dev_rules_limit(tmp_path):
    summary = main(["--split", "dev", "--intake", "rules", "--limit", "2", "--out", str(tmp_path)])
    assert summary["cases"] == 2
    report = json.loads((tmp_path / "e2e_dev_rules.json").read_text("utf-8"))
    assert report["split"] == "dev" and report["intake"] == "rules"
    assert len(report["cases"]) == 2
    assert set(report["summary"]) >= SUMMARY_KEYS
    assert report["summary"]["writes_without_approval"] == 0
    assert report["summary"]["seeded_catch_rate"] == 1.0
