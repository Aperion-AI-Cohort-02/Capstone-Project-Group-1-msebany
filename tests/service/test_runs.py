"""service/runs.py: start -> awaiting_approval -> approve / reject, status and continue.

Rules only (use_gemini=False) with the oracle intake on case_001, so the run is offline and
fast. The async generators are driven with asyncio.run, so no async test plugin is needed.
"""

import asyncio

import pytest

pytest.importorskip("langgraph")

from conftest import AS_OF, CASE_001

from priorauth.agents.graph import build_graph, make_sqlite_checkpointer
from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import ApprovalDecision
from priorauth.service import runs

CASE_ID = CASE_001.name
SAVED_FILES = {"letter.txt", "packet.json", "readiness.json", "approval.json", "packet.pdf"}


@pytest.fixture
def out(tmp_path):
    return tmp_path / "runs"


@pytest.fixture
def graph(out):
    return build_graph(intake_fn=oracle_intake, output_dir=out, use_gemini=False)


def collect(agen) -> list[runs.StepEvent]:
    async def drain():
        return [event async for event in agen]

    return asyncio.run(drain())


def start(graph) -> list[runs.StepEvent]:
    return collect(runs.start(graph, CASE_001, AS_OF))


def decide(graph, decision, reviewer="Dana Reviewer", note=None):
    return asyncio.run(runs.resume_with_decision(graph, CASE_ID, decision, reviewer, note))


def test_start_streams_steps_until_the_approval_gate(graph, out):
    assert not runs.has_checkpoint(graph, CASE_ID)
    assert runs.status(graph, CASE_ID).status == "not_started"

    events = start(graph)

    kinds = [e.kind for e in events]
    assert kinds[0] == "run_started" and events[0].run_id
    assert kinds[-1] == "awaiting_approval"
    assert set(kinds[1:-1]) == {"step_finished"}
    nodes = [e.node for e in events if e.kind == "step_finished"]
    assert nodes[0] == "coordinator"
    for step in ("intake_documents", "search_policy", "assess_readiness", "draft_packet"):
        assert step in nodes
    assert "save_packet" not in nodes
    assert all(e.case_id == CASE_ID for e in events)

    assert runs.has_checkpoint(graph, CASE_ID)
    st = runs.status(graph, CASE_ID)
    assert st.status == "awaiting_approval"
    assert st.current_step == "await_approval"
    assert st.steps[-1] == "await_approval"
    assert st.decision is ApprovalDecision.PENDING
    assert not out.exists()  # nothing is saved before a person approves


def test_events_carry_no_letter_or_document_text(graph):
    events = start(graph)
    letter = runs.current_state(graph, runs.thread_config(CASE_ID)).packet.letter_text
    for e in events:
        dumped = e.model_dump_json()
        assert letter[:40] not in dumped
        assert set(e.model_dump()) == {"kind", "case_id", "node", "run_id"}


def test_approve_saves_the_packet(graph, out):
    start(graph)
    state = decide(graph, ApprovalDecision.APPROVED, note="ok")

    assert state.approval.decision is ApprovalDecision.APPROVED
    assert state.approval.reviewer == "Dana Reviewer"
    assert state.approval.note == "ok"
    assert {p.name for p in (out / CASE_ID).iterdir()} == SAVED_FILES
    st = runs.status(graph, CASE_ID)
    assert (st.status, st.decision) == ("finished", ApprovalDecision.APPROVED)
    assert st.current_step is None


@pytest.mark.parametrize(
    "decision", [ApprovalDecision.REJECTED, ApprovalDecision.CHANGES_REQUESTED]
)
def test_reject_or_changes_requested_saves_nothing(graph, out, decision):
    start(graph)
    state = decide(graph, decision)

    assert state.approval.decision is decision
    assert not out.exists()
    st = runs.status(graph, CASE_ID)
    assert (st.status, st.decision) == ("finished", decision)


def test_decision_only_while_waiting(graph):
    with pytest.raises(ValueError, match="not waiting"):
        decide(graph, ApprovalDecision.APPROVED)  # never started
    start(graph)
    decide(graph, ApprovalDecision.REJECTED)
    with pytest.raises(ValueError, match="not waiting"):
        decide(graph, ApprovalDecision.APPROVED)  # already decided: no second decision


def test_pending_is_not_a_decision(graph, out):
    start(graph)
    with pytest.raises(ValueError, match="decision is required"):
        decide(graph, ApprovalDecision.PENDING)
    assert runs.status(graph, CASE_ID).status == "awaiting_approval"
    assert not out.exists()


def test_continue_needs_a_saved_run(graph):
    with pytest.raises(ValueError, match="no saved run"):
        collect(runs.continue_run(graph, CASE_ID))


def test_continue_at_the_gate_only_reports_waiting(graph, out):
    start(graph)
    before = runs.status(graph, CASE_ID).steps

    events = collect(runs.continue_run(graph, CASE_ID))

    assert [e.kind for e in events] == ["awaiting_approval"]
    assert runs.status(graph, CASE_ID).steps == before  # nothing re-ran
    assert not out.exists()


def test_continue_picks_up_a_run_stopped_part_way(out):
    # interrupt_before stops the run after intake, as a crash between steps would.
    graph = build_graph(intake_fn=oracle_intake, output_dir=out, use_gemini=False)
    config = runs.thread_config(CASE_ID)
    graph.invoke(runs.initial_state(CASE_001, AS_OF), config, interrupt_before=["search_policy"])
    st = runs.status(graph, CASE_ID)
    assert (st.status, st.current_step) == ("running", "search_policy")

    events = collect(runs.continue_run(graph, CASE_ID))

    nodes = [e.node for e in events if e.kind == "step_finished"]
    assert nodes[0] == "search_policy" and "intake_documents" not in nodes
    assert events[-1].kind == "awaiting_approval"


def test_worker_errors_reach_the_consumer(out):
    def broken_intake(case_dir):
        raise RuntimeError("intake exploded")

    graph = build_graph(intake_fn=broken_intake, output_dir=out, use_gemini=False)
    with pytest.raises(RuntimeError, match="intake exploded"):
        start(graph)


def test_new_runs_use_the_settings_token_budget(graph, monkeypatch):
    from priorauth import config

    monkeypatch.setattr(
        runs, "get_settings", lambda: config.Settings(_env_file=None, token_budget=1234)
    )
    start(graph)
    state = runs.current_state(graph, runs.thread_config(CASE_ID))
    assert state.guards.max_tokens == 1234


def test_works_with_the_sqlite_checkpointer(tmp_path, out):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    graph = build_graph(
        intake_fn=oracle_intake,
        output_dir=out,
        use_gemini=False,
        checkpointer=make_sqlite_checkpointer(tmp_path / "cp.sqlite"),
    )
    assert start(graph)[-1].kind == "awaiting_approval"
    decide(graph, ApprovalDecision.APPROVED)
    assert {p.name for p in (out / CASE_ID).iterdir()} == SAVED_FILES


@pytest.mark.parametrize("via", ["sync", "async"])
def test_trace_run_names(graph, via):
    """The run to the gate and the reviewer's decision are separate traces with their own
    names (the CLI and ReviewService resume with the config kept from prepare)."""
    from langchain_core.tracers.context import collect_runs

    with collect_runs() as runs_seen:
        if via == "sync":
            config, _ = runs.prepare(graph, CASE_001, AS_OF)
            runs.resume(graph, config, ApprovalDecision.REJECTED, "Dana Reviewer")
        else:
            start(graph)
            decide(graph, ApprovalDecision.REJECTED)
    assert [r.name for r in runs_seen.traced_runs] == ["prepare_case", "review_decision"]
