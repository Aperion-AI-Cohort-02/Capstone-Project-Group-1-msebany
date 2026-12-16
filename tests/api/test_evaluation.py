"""GET /evaluation/summary: each report's summary block only, never per-case rows."""

import json

import pytest

from priorauth.api.routes import evaluation as evaluation_route

from .support import ROOT


@pytest.fixture
def reports(tmp_path, monkeypatch):
    folder = tmp_path / "reports"
    folder.mkdir()
    monkeypatch.setattr(evaluation_route, "REPORTS_DIR", folder)
    return folder


def test_summaries_only(api, reports):
    (reports / "e2e_dev_rules.json").write_text(
        json.dumps({"split": "dev", "summary": {"route_accuracy": 0.733}, "cases": [{"id": "x"}]})
    )
    (reports / "risk.json").write_text(json.dumps({"models": ["xgb"]}))  # no summary: skipped
    (reports / "broken.json").write_text("{not json")
    r = api.get("/evaluation/summary")
    assert r.status_code == 200
    assert r.json() == {"reports": {"e2e_dev_rules": {"route_accuracy": 0.733}}}


def test_no_reports_folder_is_empty(api, tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation_route, "REPORTS_DIR", tmp_path / "missing")
    assert api.get("/evaluation/summary").json() == {"reports": {}}


def test_the_committed_reports_send_exactly_their_summary_blocks(api, monkeypatch):
    monkeypatch.setattr(evaluation_route, "REPORTS_DIR", ROOT / "reports")
    body = api.get("/evaluation/summary").json()
    assert "e2e_dev_rules" in body["reports"]
    for name, summary in body["reports"].items():
        on_disk = json.loads((ROOT / "reports" / f"{name}.json").read_text(encoding="utf-8"))
        assert summary == on_disk["summary"]  # the per-case "cases" rows are never sent
