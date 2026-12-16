"""service/cases.py: a stored case runs to the gate with its steps, run id and status in the
database; decisions set the status; only approval saves. Rules only, oracle facts of
case_001 (the stored copy has no gold files), tmp LocalStorage and in-memory SQLite."""

import asyncio

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("sqlalchemy")

from conftest import CASE_001

from priorauth.agents.graph import build_graph
from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import ApprovalDecision
from priorauth.service import cases
from priorauth.storage import LocalStorage
from priorauth.storage.db import Database

CASE_ID = "case_api1"


def case_001_facts(_case_dir):
    return oracle_intake(CASE_001 / "documents")


@pytest.fixture
def env(tmp_path):
    storage = LocalStorage(tmp_path / "runs", tmp_path / "cases")
    db = Database("sqlite://")
    db.create_all()
    for p in sorted((CASE_001 / "documents").iterdir()):
        storage.save_document(CASE_ID, p.name, p.read_bytes())
        db.add_document(CASE_ID, p.name, p.name, p.stat().st_size)
    db.upsert_case(CASE_ID, status="new")
    graph = build_graph(
        intake_fn=case_001_facts, storage=storage, db=db, use_gemini=False, client=None
    )
    return graph, storage, db, tmp_path


def run(graph, storage, db, tmp_path, *, stop_after: int | None = None):
    async def drain():
        out = []
        agen = cases.run_events(graph, storage, db, CASE_ID, tmp_path / "work")
        async for event in agen:
            out.append(event)
            if stop_after is not None and len(out) >= stop_after:
                await agen.aclose()
                break
        return out

    return asyncio.run(drain())


def test_run_records_steps_run_id_and_status(env):
    graph, storage, db, tmp_path = env
    events = run(graph, storage, db, tmp_path)
    assert events[0].kind == "run_started" and events[-1].kind == "awaiting_approval"
    nodes = [e.node for e in events if e.kind == "step_finished"]
    assert [s["step"] for s in db.list_steps(CASE_ID)] == nodes
    assert db.latest_run_id(CASE_ID) == events[0].run_id
    assert db.get_case(CASE_ID)["status"] == "awaiting_approval"
    # intake read the downloaded copy in the work folder
    assert (tmp_path / "work" / CASE_ID / "documents").is_dir()


def test_a_second_call_at_the_gate_only_reports_it(env):
    graph, storage, db, tmp_path = env
    run(graph, storage, db, tmp_path)
    steps = db.list_steps(CASE_ID)
    events = run(graph, storage, db, tmp_path)
    assert [e.kind for e in events] == ["awaiting_approval"]
    assert db.list_steps(CASE_ID) == steps


def test_a_consumer_that_leaves_early_still_gets_the_real_status(env):
    graph, storage, db, tmp_path = env
    run(graph, storage, db, tmp_path, stop_after=2)
    assert db.get_case(CASE_ID)["status"] == "awaiting_approval"


def test_a_failing_run_sets_error(env):
    _, storage, db, tmp_path = env

    def boom(_case_dir):
        raise RuntimeError("intake failed")

    graph = build_graph(intake_fn=boom, storage=storage, db=db, use_gemini=False)
    with pytest.raises(RuntimeError):
        run(graph, storage, db, tmp_path)
    assert db.get_case(CASE_ID)["status"] == "error"


def test_approve_saves_and_reject_does_not(env):
    graph, storage, db, tmp_path = env
    run(graph, storage, db, tmp_path)
    state = asyncio.run(cases.decide(graph, db, CASE_ID, ApprovalDecision.APPROVED, "Dana"))
    assert state.approval.decision is ApprovalDecision.APPROVED
    assert db.get_case(CASE_ID)["status"] == "saved"
    assert db.get_packet(CASE_ID) is not None
    assert storage.get_packet_file(CASE_ID, "approval.json") is not None
    with pytest.raises(ValueError):  # no longer waiting
        asyncio.run(cases.decide(graph, db, CASE_ID, ApprovalDecision.REJECTED, "Dana"))


@pytest.mark.parametrize(
    "decision", [ApprovalDecision.REJECTED, ApprovalDecision.CHANGES_REQUESTED]
)
def test_other_decisions_save_nothing(env, decision):
    graph, storage, db, tmp_path = env
    run(graph, storage, db, tmp_path)
    asyncio.run(cases.decide(graph, db, CASE_ID, decision, "Dana", "note"))
    assert db.get_case(CASE_ID)["status"] == decision.value
    assert db.get_packet(CASE_ID) is None and db.list_approvals(CASE_ID) == []
    assert not (tmp_path / "runs").exists()


def test_case_record_and_summaries(env):
    graph, storage, db, tmp_path = env
    assert cases.case_record(graph, db, "case_404") is None
    before = cases.case_record(graph, db, CASE_ID)
    assert before.state is None and not before.waiting and before.run_id is None
    summaries, total = cases.case_summaries(graph, db)
    assert total == 1 and summaries[0].route is None

    run(graph, storage, db, tmp_path)
    rec = cases.case_record(graph, db, CASE_ID)
    assert rec.waiting and rec.current_step == "await_approval"
    assert rec.state.readiness is not None and rec.packet is None
    assert rec.history and len(rec.documents) == len(list((CASE_001 / "documents").iterdir()))
    summaries, _ = cases.case_summaries(graph, db)
    assert summaries[0].route == rec.state.readiness.route.value
