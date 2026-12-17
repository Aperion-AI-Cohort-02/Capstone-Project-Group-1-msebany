"""save_packet writes only through Storage (and the optional Database), only after approval.

A RecordingStorage stands in for local folders or Vercel Blob: if any path other than an
approved decision reached save_packet, it would see a call.
"""

import json
from pathlib import Path

import pytest

pytest.importorskip("langgraph")

from conftest import AS_OF, CASE_001

from priorauth.agents.graph import build_graph
from priorauth.intake.oracle import oracle_intake
from priorauth.run import is_waiting_for_approval, resume, start
from priorauth.schemas import Approval, ApprovalDecision, CaseState
from priorauth.storage import Storage

FILES = {"letter.txt", "packet.json", "readiness.json", "approval.json", "packet.pdf"}


class RecordingStorage:
    """Implements Storage and records every write; reads find nothing."""

    def __init__(self):
        self.calls: list[tuple] = []

    def save_document(self, case_id, name, data, content_type=None):
        self.calls.append(("save_document", case_id, name))
        return name

    def list_documents(self, case_id):
        return []

    def get_document(self, case_id, name):
        return None

    def download_case_to(self, case_id, tmp_dir: Path) -> Path:
        return Path(tmp_dir) / case_id

    def save_packet_files(self, case_id, files):
        self.calls.append(("save_packet_files", case_id, dict(files)))
        return f"mem://runs/{case_id}/"

    def get_packet_file(self, case_id, name):
        return None

    def delete_case(self, case_id):
        self.calls.append(("delete_case", case_id))


@pytest.fixture(autouse=True)
def no_gemini_key(monkeypatch):
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(v, "")


@pytest.fixture
def store():
    s = RecordingStorage()
    assert isinstance(s, Storage)
    return s


def graph(store, tmp_path, db=None):
    # output_dir is set too: with a storage given, nothing may appear there either
    return build_graph(
        intake_fn=oracle_intake,
        output_dir=tmp_path / "runs",
        use_gemini=False,
        storage=store,
        db=db,
    )


def test_paused_run_writes_nothing(store, tmp_path):
    g = graph(store, tmp_path)
    config, _ = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert store.calls == []


@pytest.mark.parametrize(
    "decision", [ApprovalDecision.REJECTED, ApprovalDecision.CHANGES_REQUESTED]
)
def test_anything_but_approval_writes_nothing(store, tmp_path, decision):
    g = graph(store, tmp_path)
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, decision, "reviewer-1")
    assert store.calls == []
    assert not (tmp_path / "runs").exists()


def test_approval_writes_once_through_storage(store, tmp_path):
    g = graph(store, tmp_path)
    config, _ = start(g, CASE_001, AS_OF)
    s = resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert len(store.calls) == 1
    op, case_id, files = store.calls[0]
    assert (op, case_id, set(files)) == ("save_packet_files", "case_001", FILES)
    assert files["letter.txt"].decode("utf-8") == s.packet.letter_text
    assert json.loads(files["approval.json"])["decision"] == "approved"
    assert not (tmp_path / "runs").exists()  # the given storage, not output_dir


def test_approval_stores_a_packet_pdf(store, tmp_path):
    pytest.importorskip("reportlab")
    g = graph(store, tmp_path)
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    pdf = store.calls[0][2]["packet.pdf"]
    assert pdf.startswith(b"%PDF") and b"%%EOF" in pdf[-1024:]


def test_pdf_failure_does_not_block_the_approved_packet(store, tmp_path, monkeypatch):
    """GET /packet.pdf renders one later; the approval itself must still be saved."""
    from priorauth.agents import graph as graph_mod

    def boom(*a, **kw):
        raise RuntimeError("no fonts")

    monkeypatch.setattr(graph_mod, "render_packet_pdf", boom)
    g = graph(store, tmp_path)
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert set(store.calls[0][2]) == FILES - {"packet.pdf"}


def test_default_storage_is_output_dir(tmp_path):
    g = build_graph(intake_fn=oracle_intake, output_dir=tmp_path / "runs", use_gemini=False)
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert {p.name for p in (tmp_path / "runs" / "case_001").iterdir()} == FILES


@pytest.mark.parametrize(
    "decision",
    [ApprovalDecision.PENDING, ApprovalDecision.REJECTED, ApprovalDecision.CHANGES_REQUESTED],
)
def test_save_packet_node_refuses_unapproved_state(store, tmp_path, decision):
    """Defence in depth: even called directly, the node refuses and writes nothing."""
    g = graph(store, tmp_path)
    config, s = start(g, CASE_001, AS_OF)
    state = CaseState.model_validate(s.model_dump()).model_copy(
        update={"approval": Approval(decision=decision, reviewer="x")}
    )
    node = g.builder.nodes["save_packet"].runnable
    with pytest.raises(RuntimeError, match="not approved"):
        node.invoke(state)
    assert store.calls == []


def test_metadata_rows_only_after_approval(store, tmp_path):
    pytest.importorskip("sqlalchemy")
    from priorauth.storage.db import Database

    db = Database("sqlite://")
    db.create_all()
    g = graph(store, tmp_path, db=db)

    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, ApprovalDecision.REJECTED, "reviewer-1")
    assert db.get_packet("case_001") is None and db.list_approvals("case_001") == []

    g = graph(store, tmp_path, db=db)  # a fresh run of the same case
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    row = db.get_packet("case_001")
    assert row["location"] == "mem://runs/case_001/"
    assert [a["decision"] for a in db.list_approvals("case_001")] == ["approved"]
