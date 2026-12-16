"""Run metadata tables on in-memory SQLite (the same Core code runs on Postgres)."""

from datetime import date, datetime

import pytest

pytest.importorskip("sqlalchemy")
pytest.importorskip("pydantic_settings")

from conftest import AS_OF
from pydantic import SecretStr

from priorauth.config import Settings
from priorauth.rules.engine import assess
from priorauth.schemas import (
    Approval,
    ApprovalDecision,
    Packet,
    Readiness,
    ReviewerMessage,
    Route,
)
from priorauth.storage.db import Database, engine_url, get_database, metadata

PACKET = Packet(route=Route.STANDARD, letter_text="CPT 72148 request", claims=[])


@pytest.fixture
def readiness(case) -> Readiness:
    return assess(case.facts, case.documents, AS_OF)


@pytest.fixture
def db():
    d = Database("sqlite://")
    d.create_all()
    return d


def test_creates_the_six_tables(db):
    assert set(metadata.tables) == {"cases", "documents", "steps", "packets", "approvals", "chat"}


def test_upsert_case(db):
    db.upsert_case("case_001", as_of=date(2026, 12, 1), status="preparing")
    db.upsert_case("case_001", status="waiting")
    row = db.get_case("case_001")
    assert row["as_of"] == date(2026, 12, 1) and row["status"] == "waiting"
    assert db.get_case("case_002") is None
    assert [c["case_id"] for c in db.list_cases()] == ["case_001"]


def test_documents_replace_by_name(db):
    db.add_document("case_001", "referral.pdf", "cases/case_001/documents/referral.pdf", 10)
    db.add_document("case_001", "referral.pdf", "k2", 20, "application/pdf")
    db.add_document("case_001", "clinical_note.docx", "k3", 5)
    docs = db.list_documents("case_001")
    assert [(d["name"], d["storage_key"], d["size"]) for d in docs] == [
        ("clinical_note.docx", "k3", 5),
        ("referral.pdf", "k2", 20),
    ]
    assert db.get_case("case_001")["status"] == "new"  # the case row is created on demand


def test_document_keeps_the_original_name(db):
    db.add_document("case_x1", "a1b2c3.pdf", "k", 3, "application/pdf", original_name="my scan.pdf")
    db.add_document("case_x1", "d4e5f6.png", "k2", 4)
    names = {d["name"]: d["original_name"] for d in db.list_documents("case_x1")}
    assert names == {"a1b2c3.pdf": "my scan.pdf", "d4e5f6.png": None}


def test_steps_are_numbered_per_case(db):
    assert db.add_step("case_001", "intake_documents") == 1
    assert db.add_step("case_001", "search_policy") == 2
    assert db.add_step("case_002", "intake_documents") == 1
    assert [s["step"] for s in db.list_steps("case_001")] == ["intake_documents", "search_policy"]
    db.clear_steps("case_001")
    assert db.list_steps("case_001") == [] and len(db.list_steps("case_002")) == 1


def test_packet_record_round_trip_and_replace(db, readiness):
    db.save_packet_record("case_001", PACKET, readiness, "runs/case_001/")
    row = db.get_packet("case_001")
    assert row["route"] == "standard"
    assert Packet.model_validate(row["packet"]) == PACKET
    assert Readiness.model_validate(row["readiness"]) == readiness
    assert db.get_case("case_001")["status"] == "saved"
    db.save_packet_record("case_001", PACKET, readiness, "elsewhere")
    assert db.get_packet("case_001")["location"] == "elsewhere"
    assert db.get_packet("case_002") is None


def test_approvals_keep_history(db):
    when = datetime(2026, 12, 1, 10, 0)
    db.add_approval("case_001", Approval(decision=ApprovalDecision.CHANGES_REQUESTED, reviewer="r"))
    db.add_approval(
        "case_001",
        Approval(decision=ApprovalDecision.APPROVED, reviewer="r", note="ok", decided_at=when),
    )
    rows = db.list_approvals("case_001")
    assert [r["decision"] for r in rows] == ["changes_requested", "approved"]
    assert rows[1]["decided_at"] == when and rows[1]["note"] == "ok"


def test_chat(db):
    db.add_chat("case_001", ReviewerMessage(role="reviewer", content="Why standard?"))
    db.add_chat(
        "case_001",
        ReviewerMessage(role="coordinator", content="C1.1 met", citations=["clinical_note.docx:3"]),
    )
    rows = db.list_chat("case_001")
    assert [(r["role"], r["citations"]) for r in rows] == [
        ("reviewer", []),
        ("coordinator", ["clinical_note.docx:3"]),
    ]


def test_unsafe_case_id_is_rejected(db):
    with pytest.raises(ValueError):
        db.upsert_case("../x")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("sqlite://", "sqlite://"),
    ],
)
def test_engine_url(url, expected):
    assert engine_url(url) == expected


def test_get_database(monkeypatch, tmp_path):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert get_database(Settings(_env_file=None)) is None
    url = f"sqlite:///{(tmp_path / 'meta.db').as_posix()}"
    db = get_database(Settings(_env_file=None, database_url=SecretStr(url)))
    db.upsert_case("case_001")
    assert db.get_case("case_001") is not None
