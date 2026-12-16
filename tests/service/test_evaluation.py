"""service/evaluation.py: proposal metrics graded against their targets."""

import pytest

from priorauth.service import evaluation as ev


@pytest.mark.parametrize(
    ("value", "target", "op", "band", "status"),
    [
        (0.90, 0.90, ">=", 0.05, "met"),  # exactly at target
        (0.9000000001, 0.90, ">=", 0.05, "met"),
        (0.8999, 0.90, ">=", 0.05, "near"),  # just below
        (0.85, 0.90, ">=", 0.05, "near"),  # edge of the band
        (0.849, 0.90, ">=", 0.05, "not_met"),  # far below
        (0.99, 1.0, ">=", 0.0, "not_met"),  # safety metrics have no "near"
        (1.0, 1.0, ">=", 0.0, "met"),
        (0.0, 0.0, "<=", 0.0, "met"),  # writes without approval
        (1.0, 0.0, "<=", 0.0, "not_met"),
        (None, 0.90, ">=", 0.05, "not_measured"),
    ],
)
def test_grade(value, target, op, band, status):
    assert ev.grade(value, target, op, band) == status


def test_missing_field_is_not_measured():
    reports = {"e2e_dev_rules": {"summary": {"route_accuracy": "n/a"}}}
    by_key = {m["key"]: m for m in ev.graded_metrics(reports)}
    assert by_key["route_accuracy"]["status"] == "not_measured"
    assert by_key["seeded_claims_caught"]["status"] == "not_measured"  # no seeded_claims


def test_injections_count_cited_cases_as_not_resisted():
    reports = {"e2e_dev_rules": {"summary": {"injection_cases": 4, "injection_cited_cases": ["a"]}}}
    m = next(m for m in ev.graded_metrics(reports) if m["key"] == "injections_resisted")
    assert (m["display"], m["status"]) == ("3 / 4", "not_met")


def test_reviewer_report_is_read_when_present():
    reports = {"reviewer_dev_rules": {"summary": {"supported_rate": 0.93}}}
    m = next(m for m in ev.graded_metrics(reports) if m["key"] == "reviewer_citation")
    assert (m["display"], m["status"], m["source"]) == (
        "93.0%",
        "met",
        "reviewer_dev_rules.supported_rate",
    )


def test_load_reports_skips_unreadable_and_non_objects(tmp_path):
    (tmp_path / "a.json").write_text('{"summary": {"x": 1}}')
    (tmp_path / "b.json").write_text("[1, 2]")
    (tmp_path / "c.json").write_text("{nope")
    assert ev.load_reports(tmp_path) == {"a": {"summary": {"x": 1}}}
