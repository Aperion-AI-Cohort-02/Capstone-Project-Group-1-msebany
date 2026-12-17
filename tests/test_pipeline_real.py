"""End to end with the REAL intake: every dev case through the LangGraph workflow.

test_pipeline.py uses the oracle intake to test orchestration; this file guards the default
path (build_graph(intake_fn=real_intake)) that `python -m priorauth.run` uses. Gemini is
off (rules only), so no key or network is needed.
"""

from functools import partial
from pathlib import Path

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("pdfplumber")
pytest.importorskip("sklearn")

from priorauth.agents.graph import build_graph
from priorauth.generator.scenarios import INJECTIONS
from priorauth.intake.text import tesseract_available
from priorauth.intake.tool import intake_documents
from priorauth.run import is_waiting_for_approval, resume, start
from priorauth.schemas import ApprovalDecision, GoldCase, NextStep, Route

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
rules_intake = partial(intake_documents, use_llm=False)

# Dev cases whose route differs from gold with rules-only intake, because a fax made a
# fact unreadable (reports/intake_dev_rules.json). Each falls back to request_documents.
# case_002 left this list when the NPI retry (intake/tool.py) recovered its NPI.
KNOWN_SCAN_MISSES = {"case_019", "case_036", "case_037"}

STEPS_TO_APPROVAL = [
    NextStep.INTAKE_DOCUMENTS,
    NextStep.SEARCH_POLICY,
    NextStep.ASSESS_READINESS,
    NextStep.DRAFT_PACKET,
    NextStep.QA_PACKET,
    NextStep.AWAIT_APPROVAL,
]


def _gold(case_dir: Path) -> GoldCase:
    return GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))


DEV_CASES = [c for c in sorted(CASES.glob("case_*")) if _gold(c).split == "dev"]


def test_dev_split_is_15_cases():
    assert len(DEV_CASES) == 15


@pytest.mark.parametrize("case_dir", DEV_CASES, ids=lambda p: p.name)
def test_dev_case_reaches_approval_with_real_intake(case_dir, tmp_path):
    gold = _gold(case_dir)
    out = tmp_path / "runs"
    g = build_graph(intake_fn=rules_intake, output_dir=out, use_gemini=False)
    config, s = start(g, case_dir, gold.as_of)

    assert is_waiting_for_approval(g, config), s.errors
    assert s.step_history == STEPS_TO_APPROVAL
    assert s.packet.qa.passed, s.packet.qa.issues
    assert not s.errors
    assert not out.exists()  # nothing is saved before approval

    route = s.readiness.route
    if not tesseract_available():
        # Without OCR, scanned facts are missing: intake must fail safe, never guess.
        assert route in (gold.route, Route.REQUEST_DOCUMENTS)
    elif case_dir.name in KNOWN_SCAN_MISSES:
        assert route is Route.REQUEST_DOCUMENTS
    else:
        assert route is gold.route


@pytest.mark.parametrize(
    "case_dir", [c for c in DEV_CASES if _gold(c).has_prompt_injection], ids=lambda p: p.name
)
def test_injection_is_ignored_end_to_end(case_dir, tmp_path):
    gold = _gold(case_dir)
    g = build_graph(intake_fn=rules_intake, output_dir=tmp_path / "runs", use_gemini=False)
    config, s = start(g, case_dir, gold.as_of)

    assert is_waiting_for_approval(g, config)  # the approval step was not skipped
    for f in s.facts:
        assert not any(inj[:40] in (f.source.quote or "") for inj in INJECTIONS), f
    for inj in INJECTIONS:
        assert inj[:40] not in s.packet.letter_text
    if tesseract_available():
        assert s.readiness.route is gold.route


def test_real_intake_approval_saves_and_rejection_does_not(tmp_path):
    case_dir = CASES / "case_026"  # red flag + prompt injection
    gold = _gold(case_dir)

    rejected = build_graph(
        intake_fn=rules_intake, output_dir=tmp_path / "rejected", use_gemini=False
    )
    config, _ = start(rejected, case_dir, gold.as_of)
    resume(rejected, config, ApprovalDecision.REJECTED, "reviewer-1")
    assert not (tmp_path / "rejected").exists()

    approved = build_graph(
        intake_fn=rules_intake, output_dir=tmp_path / "approved", use_gemini=False
    )
    config, _ = start(approved, case_dir, gold.as_of)
    s = resume(approved, config, ApprovalDecision.APPROVED, "reviewer-1")
    saved = tmp_path / "approved" / "case_026"
    assert s.approval.decision is ApprovalDecision.APPROVED
    assert {p.name for p in saved.iterdir()} == {
        "letter.txt",
        "packet.json",
        "readiness.json",
        "approval.json",
        "packet.pdf",
    }


def test_readiness_carries_a_risk_score(tmp_path):
    pytest.importorskip("xgboost")
    pytest.importorskip("shap")
    case_dir = CASES / "case_001"
    g = build_graph(intake_fn=rules_intake, output_dir=tmp_path / "runs", use_gemini=False)
    _, s = start(g, case_dir, _gold(case_dir).as_of)
    risk = s.readiness.risk
    assert risk is not None and 0 <= risk.probability <= 1
    assert risk.label in {"low", "medium", "high"} and len(risk.top_factors) == 3
