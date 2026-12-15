"""End to end: case_001 through the LangGraph workflow, including the approval gate."""

import pytest

pytest.importorskip("langgraph")  # agents extra; skipped on a minimal ".[dev]" install

from conftest import AS_OF, CASE_001

from priorauth.agents import graph as graph_module
from priorauth.agents.graph import build_graph
from priorauth.intake.oracle import oracle_intake  # these tests are about orchestration
from priorauth.run import is_waiting_for_approval, resume, start
from priorauth.schemas import ApprovalDecision, LetterClaim, NextStep, Route


@pytest.fixture(autouse=True)
def no_gemini_key(tmp_path, monkeypatch):
    """No key anywhere (and no .env in the working folder): use_gemini="auto" means rules."""
    for v in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.setenv(v, "")
        monkeypatch.delenv(v)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def out(tmp_path):
    return tmp_path / "runs"


@pytest.fixture
def clock(monkeypatch):
    """A fake run clock: tests move it forward instead of sleeping."""
    now = [1000.0]
    monkeypatch.setattr(graph_module, "_now", lambda: now[0])
    return now


def test_pauses_for_approval_and_saves_nothing_yet(out):
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config, s = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert s.step_history == [
        NextStep.INTAKE_DOCUMENTS,
        NextStep.SEARCH_POLICY,
        NextStep.ASSESS_READINESS,
        NextStep.DRAFT_PACKET,
        NextStep.QA_PACKET,
        NextStep.AWAIT_APPROVAL,
    ]
    assert s.readiness.route is Route.STANDARD
    assert s.packet.qa.passed
    assert not out.exists()


def test_approval_saves_packet(out):
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config, _ = start(g, CASE_001, AS_OF)
    s = resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert s.approval.decision is ApprovalDecision.APPROVED
    saved = out / "case_001"
    assert {p.name for p in saved.iterdir()} == {
        "letter.txt",
        "packet.json",
        "readiness.json",
        "approval.json",
    }
    assert "CPT 72148" in (saved / "letter.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "decision", [ApprovalDecision.REJECTED, ApprovalDecision.CHANGES_REQUESTED]
)
def test_anything_but_approval_saves_nothing(out, decision):
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config, _ = start(g, CASE_001, AS_OF)
    resume(g, config, decision, "reviewer-1")
    assert not out.exists()


def test_save_is_reachable_only_through_approval():
    edges = build_graph().get_graph().edges
    into_save = {e.source for e in edges if e.target == "save_packet"}
    assert into_save == {NextStep.AWAIT_APPROVAL.value}


def test_qa_failures_stop_without_reaching_approval(out, monkeypatch):
    real = graph_module.draft_packet

    def bad_drafter(state):
        p = real(state)
        claim = LetterClaim(text="Approved under clause C9.9.", policy_clauses=["C9.9"])
        return p.model_copy(
            update={"claims": [*p.claims, claim], "letter_text": p.letter_text + claim.text}
        )

    monkeypatch.setattr(graph_module, "draft_packet", bad_drafter)
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config, s = start(g, CASE_001, AS_OF)
    assert not is_waiting_for_approval(g, config)
    assert NextStep.AWAIT_APPROVAL not in s.step_history
    assert s.step_history.count(NextStep.QA_PACKET) == 3
    assert s.errors == ["letter failed QA 3 times"]
    assert not out.exists()


def test_step_guard_stops_the_run(out):
    from priorauth.schemas import CaseState, RunGuards

    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config = {"configurable": {"thread_id": "guard"}}
    g.invoke(
        CaseState(
            case_id="case_001",
            case_dir=str(CASE_001 / "documents"),
            as_of=AS_OF,
            guards=RunGuards(max_steps=3),
        ),
        config,
    )
    s = graph_module.CaseState.model_validate(g.get_state(config).values)
    assert s.step_history[-1] is NextStep.FINISH
    assert "step limit" in s.errors[0]
    assert not is_waiting_for_approval(g, config)


def test_time_guard_finishes(out, clock):
    def slow_intake(case_dir):
        clock[0] += 301  # intake takes longer than max_seconds (300)
        return oracle_intake(case_dir)

    g = build_graph(intake_fn=slow_intake, output_dir=out)
    config, s = start(g, CASE_001, AS_OF)
    assert s.step_history == [NextStep.INTAKE_DOCUMENTS, NextStep.FINISH]
    assert s.errors == ["time limit of 300 s reached"]
    assert not is_waiting_for_approval(g, config)


def test_time_guard_counts_from_each_run_start(out, clock):
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    start(g, CASE_001, AS_OF)
    clock[0] += 10_000  # a second run on the same graph and thread starts its own clock
    _, s = start(g, CASE_001, AS_OF)
    assert s.step_history[-1] is NextStep.AWAIT_APPROVAL and s.errors == []


def test_time_paused_at_approval_does_not_count(out, clock):
    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config, _ = start(g, CASE_001, AS_OF)
    clock[0] += 10_000  # the reviewer takes hours
    s = resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert s.approval.decision is ApprovalDecision.APPROVED and s.errors == []
    assert (out / "case_001" / "letter.txt").exists()  # guards never block an approved save


def test_token_guard_finishes(out):
    from priorauth.schemas import CaseState, RunGuards

    g = build_graph(intake_fn=oracle_intake, output_dir=out)
    config = {"configurable": {"thread_id": "tokens"}}
    g.invoke(
        CaseState(
            case_id="case_001",
            case_dir=str(CASE_001 / "documents"),
            as_of=AS_OF,
            guards=RunGuards(max_tokens=500, tokens_used=500),
        ),
        config,
    )
    s = graph_module.CaseState.model_validate(g.get_state(config).values)
    assert s.step_history == [NextStep.FINISH]
    assert s.errors == ["token limit of 500 reached"]
    assert not is_waiting_for_approval(g, config)
