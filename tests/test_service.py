"""The service layer the review screen (and any later API) calls."""

import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langgraph.checkpoint.sqlite")

from conftest import AS_OF, CASE_001
from fakes import FakeGemini

from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import ApprovalDecision, Route
from priorauth.service import ReviewService, list_cases


@pytest.fixture
def make(tmp_path):
    def _make(**kw):
        return ReviewService(
            cases_dir=CASE_001.parent,
            checkpoint_path=tmp_path / "cp.sqlite",
            output_dir=tmp_path / "runs",
            intake_fn=oracle_intake,
            use_gemini=False,
            **kw,
        )

    return _make


def test_list_cases_reads_ids_and_dates_only():
    cases = list_cases(CASE_001.parent)
    assert len(cases) == 40
    first = cases[0]
    assert first.case_id == "case_001" and first.as_of == AS_OF
    assert not hasattr(first, "route")  # gold answers stay out of the screen


def test_prepare_pauses_for_approval(make, tmp_path):
    svc = make()
    view = svc.prepare("case_001")
    assert view.waiting
    assert view.state.readiness.route is Route.STANDARD
    assert view.state.as_of == AS_OF
    assert view.saved_to is None
    assert not (tmp_path / "runs").exists()


def test_approve_saves_and_reject_does_not(make, tmp_path):
    svc = make()
    svc.prepare("case_001")
    view = svc.decide("case_001", ApprovalDecision.APPROVED, "Pat Reviewer", "ok")
    assert not view.waiting
    assert view.state.approval.decision is ApprovalDecision.APPROVED
    assert view.saved_to == tmp_path / "runs" / "case_001"
    approval = json.loads((view.saved_to / "approval.json").read_text(encoding="utf-8"))
    assert approval["reviewer"] == "Pat Reviewer"

    svc.prepare("case_001")  # a new run replaces the old one
    view = svc.decide("case_001", ApprovalDecision.REJECTED, "Pat Reviewer")
    assert view.state.approval.decision is ApprovalDecision.REJECTED
    assert view.saved_to is None


def test_decide_needs_a_paused_run(make):
    svc = make()
    with pytest.raises(ValueError):
        svc.decide("case_001", ApprovalDecision.APPROVED, "x")
    svc.prepare("case_001")
    svc.decide("case_001", ApprovalDecision.REJECTED, "x")
    with pytest.raises(ValueError):  # already decided
        svc.decide("case_001", ApprovalDecision.APPROVED, "x")


def test_decide_needs_a_reviewer_name(make):
    svc = make()
    svc.prepare("case_001")
    with pytest.raises(ValueError):
        svc.decide("case_001", ApprovalDecision.APPROVED, "  ")


def test_paused_run_survives_a_restart(make, tmp_path):
    make().prepare("case_001")
    svc = make()  # a new process: same checkpoint file
    view = svc.load("case_001")
    assert view is not None and view.waiting
    view = svc.decide("case_001", ApprovalDecision.APPROVED, "Pat Reviewer")
    assert (tmp_path / "runs" / "case_001" / "letter.txt").exists()


def test_load_unknown_case_is_none(make):
    assert make().load("case_002") is None


def test_ask_logs_chat_and_keeps_waiting(make):
    fake = FakeGemini([json.dumps({"answer": "Yes.", "citations": ["C1.1"]})])
    svc = make(client=fake)
    svc.prepare("case_001")
    msg = svc.ask("case_001", "Is coverage active?")
    assert msg.content == "Yes."
    view = svc.load("case_001")
    assert view.waiting
    assert [m.content for m in view.state.reviewer_chat] == ["Is coverage active?", "Yes."]


def test_unknown_case_id_rejected(make):
    with pytest.raises(ValueError):
        make().prepare("../etc")


def test_service_saves_through_a_given_storage(make, tmp_path):
    """A non-local storage (Vercel Blob in production): the packet goes there, not to disk."""
    httpx = pytest.importorskip("httpx")
    from storage.test_blob import TOKEN, FakeBlobApi

    from priorauth.storage.blob import BlobStorage

    api = FakeBlobApi()
    store = BlobStorage(TOKEN, client=httpx.Client(transport=httpx.MockTransport(api)))
    svc = make(storage=store)
    svc.prepare("case_001")
    assert svc.load("case_001").saved_to is None and api.blobs == {}
    view = svc.decide("case_001", ApprovalDecision.REJECTED, "Pat Reviewer")
    assert view.saved_to is None and api.blobs == {}

    svc.prepare("case_001")
    view = svc.decide("case_001", ApprovalDecision.APPROVED, "Pat Reviewer")
    assert str(view.saved_to) in ("runs/case_001", "runs\\case_001")
    assert sorted(api.blobs) == [
        "runs/case_001/approval.json",
        "runs/case_001/letter.txt",
        "runs/case_001/packet.json",
        "runs/case_001/packet.pdf",
        "runs/case_001/readiness.json",
    ]
    assert not (tmp_path / "runs").exists()
