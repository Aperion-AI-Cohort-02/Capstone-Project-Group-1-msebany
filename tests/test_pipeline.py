"""End to end: case_001 through the LangGraph workflow, including the approval gate."""

import json

import pytest

pytest.importorskip("langgraph")  # agents extra; skipped on a minimal ".[dev]" install

from conftest import AS_OF, CASE_001
from fakes import FakeGemini

from priorauth.agents import graph as graph_module
from priorauth.agents.graph import build_graph
from priorauth.intake.oracle import oracle_intake  # these tests are about orchestration
from priorauth.policy import search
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
        "packet.pdf",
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


# Gemini drafts the letter (scripted fake); QA still decides, and the template is the fallback.

I, S, A, D, Q, W = (  # noqa: E741  (one letter per step keeps the sequences readable)
    NextStep.INTAKE_DOCUMENTS,
    NextStep.SEARCH_POLICY,
    NextStep.ASSESS_READINESS,
    NextStep.DRAFT_PACKET,
    NextStep.QA_PACKET,
    NextStep.AWAIT_APPROVAL,
)


def _gemini_graph(out, answers, monkeypatch):
    """A Gemini graph whose fake answers, in call order, are coordinator steps (NextStep)
    and letters (JSON strings or exceptions)."""
    monkeypatch.setattr(search, "CACHE_PATH", out.parent / "policy_embeddings.json")
    fake = FakeGemini(
        [
            json.dumps({"next_step": a.value, "reason": "next in order"})
            if isinstance(a, NextStep)
            else a
            for a in answers
        ],
        vectors=lambda t: [float(len(t) % 7 + 1), float(t.count("e") + 1)],
    )
    return build_graph(intake_fn=oracle_intake, output_dir=out, use_gemini=True, client=fake), fake


def _letter(*claims) -> str:
    return json.dumps({"claims": [{"text": t, "facts": f, "clauses": c} for t, f, c in claims]})


# case_001 (oracle intake): F13 cpt_code, F16 ordering_provider_npi, F20 icd10_codes.
GOOD_LETTER = _letter(
    ("Re: Prior authorization request for lumbar MRI (CPT 72148).", ["F13"], ["C2.1"]),
    ("The ordering provider's NPI is 1634829075.", ["F16"], ["C2.2"]),
    ("The diagnosis is M54.16.", ["F20"], ["C3.1"]),
)
BAD_LETTER = _letter(("The ordering provider's NPI is 1234567890.", ["F16"], ["C2.2"]))


def test_gemini_letter_reaches_approval(out, monkeypatch):
    g, fake = _gemini_graph(out, [I, S, A, D, GOOD_LETTER, Q, W], monkeypatch)
    config, s = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert s.step_history == [I, S, A, D, Q, W]
    assert s.packet.qa.passed and s.errors == []
    assert "The ordering provider's NPI is 1634829075." in s.packet.letter_text
    assert s.packet.letter_text != graph_module.draft_packet(s).letter_text
    assert s.packet.route is s.readiness.route is Route.STANDARD
    assert s.guards.tokens_used == 120 * 7  # 6 coordinator turns + 1 letter
    assert fake.answers == [] and not out.exists()


def test_gemini_redraft_after_failed_qa(out, monkeypatch):
    g, fake = _gemini_graph(out, [I, S, A, D, BAD_LETTER, Q, D, GOOD_LETTER, Q, W], monkeypatch)
    config, s = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert s.step_history == [I, S, A, D, Q, D, Q, W]
    assert s.packet.qa.passed and s.packet.qa.attempt == 2
    assert "1634829075" in s.packet.letter_text and "1234567890" not in s.packet.letter_text
    letter_prompts = [
        c["contents"]
        for c in fake.calls
        if c["config"] is not None and "QA issues" in c["contents"]
    ]
    assert len(letter_prompts) == 1  # only the redraft lists the previous QA issues
    assert "'1234567890' does not match any extracted fact" in letter_prompts[0]


def test_gemini_failing_qa_twice_falls_back_to_template(out, monkeypatch):
    # Two bad Gemini letters, then the template drafts attempt 3 without a Gemini call
    # (the answer list has no third letter: a third letter call would take Q as its letter).
    g, fake = _gemini_graph(
        out, [I, S, A, D, BAD_LETTER, Q, D, BAD_LETTER, Q, D, Q, W], monkeypatch
    )
    config, s = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert s.step_history == [I, S, A, D, Q, D, Q, D, Q, W]
    assert s.packet.qa.passed and s.packet.qa.attempt == 3
    assert s.packet.letter_text == graph_module.draft_packet(s).letter_text
    assert "1234567890" not in s.packet.letter_text
    assert s.errors == []
    assert fake.answers == [] and not out.exists()


def test_failed_gemini_letter_falls_back_to_template(out, monkeypatch):
    g, _ = _gemini_graph(out, [I, S, A, D, RuntimeError("429 quota"), Q, W], monkeypatch)
    config, s = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    assert s.packet.qa.passed
    assert s.packet.letter_text == graph_module.draft_packet(s).letter_text


def test_without_gemini_the_letter_is_the_template(out):
    g = build_graph(intake_fn=oracle_intake, output_dir=out, use_gemini=False)
    _, s = start(g, CASE_001, AS_OF)
    assert s.packet.qa.passed
    assert s.packet.letter_text == graph_module.draft_packet(s).letter_text
    assert s.guards.tokens_used == 0
