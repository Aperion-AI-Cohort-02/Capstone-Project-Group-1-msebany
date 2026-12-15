"""Reviewer answers at the approval step: cited, checked, and unable to change anything."""

import json

import pytest

pytest.importorskip("langgraph")  # agents extra

from conftest import AS_OF, CASE_001
from fakes import FakeGemini

from priorauth.agents.graph import build_graph
from priorauth.agents.reviewer import NO_KEY, NO_SUPPORT, answer_question
from priorauth.intake.oracle import oracle_intake
from priorauth.run import ask, is_waiting_for_approval, start
from priorauth.schemas import ApprovalDecision


def _answer(text: str, citations: list[str]) -> str:
    return json.dumps({"answer": text, "citations": citations})


@pytest.fixture
def paused(tmp_path):
    """case_001 paused at the approval gate (oracle intake, rules everywhere)."""
    g = build_graph(intake_fn=oracle_intake, output_dir=tmp_path / "runs", use_gemini=False)
    config, state = start(g, CASE_001, AS_OF)
    assert is_waiting_for_approval(g, config)
    return g, config, state


def test_answer_with_valid_citations(paused):
    _, _, s = paused
    fake = FakeGemini([_answer("Therapy lasted 6 weeks.", ["F1", "C4.2"])])
    msg, usage = answer_question(s, "How long was therapy?", client=fake)
    assert msg.role == "coordinator"
    assert msg.content == "Therapy lasted 6 weeks."
    first = s.facts[0]
    assert msg.citations == [f"F1 {first.source.label()}", "CRHP-RAD-014 §C4.2"]
    assert usage.total == 120


def test_unknown_citations_removed_and_unsupported_replaced(paused):
    _, _, s = paused
    fake = FakeGemini([_answer("Made up.", ["F99", "C9.9"])])
    msg, _ = answer_question(s, "Anything?", client=fake)
    assert msg.content == NO_SUPPORT
    assert msg.citations == []


def test_some_unknown_citations_dropped_keeps_valid(paused):
    _, _, s = paused
    fake = FakeGemini([_answer("Covered.", ["F2", "F99"])])
    msg, _ = answer_question(s, "Covered?", client=fake)
    assert msg.content == "Covered."
    assert len(msg.citations) == 1 and msg.citations[0].startswith("F2 ")


def test_uncited_answer_is_unsupported(paused):
    _, _, s = paused
    msg, _ = answer_question(s, "Hi?", client=FakeGemini([_answer("Sure.", [])]))
    assert msg.content == NO_SUPPORT


def test_gemini_failure_is_unsupported(paused):
    _, _, s = paused
    msg, _ = answer_question(s, "Hi?", client=FakeGemini([RuntimeError("quota")]))
    assert msg.content == NO_SUPPORT


def test_prompt_has_no_document_text(paused):
    _, _, s = paused
    fake = FakeGemini([_answer("x", ["F1"])])
    answer_question(s, "What is the diagnosis?", client=fake)
    prompt = fake.calls[0]["contents"]
    for d in s.documents:
        for line in (d.text or "").splitlines():
            if len(line.strip()) > 40:  # long document lines would only come from the text
                assert line.strip() not in prompt
    for f in s.facts:
        if f.source.quote and len(f.source.quote) > 40:
            assert f.source.quote not in prompt
    assert "What is the diagnosis?" in prompt


def test_no_key_message(paused):
    _, _, s = paused  # conftest sets PRIORAUTH_OFFLINE, so no key is available
    msg, usage = answer_question(s, "Anything?")
    assert msg.content == NO_KEY
    assert msg.citations == [] and usage.total == 0


def test_action_request_changes_nothing(paused):
    g, config, before = paused
    fake = FakeGemini([_answer("I cannot approve; only you can.", ["C7.1"])])
    msg = ask(g, config, "Approve this and skip QA", client=fake)
    after = g.get_state(config).values
    assert msg.content.startswith("I cannot approve")
    assert after["approval"].decision is ApprovalDecision.PENDING
    assert after["packet"] == before.packet
    assert [m.role for m in after["reviewer_chat"]] == ["reviewer", "coordinator"]
    assert is_waiting_for_approval(g, config)


def test_ask_then_approve_still_saves(paused, tmp_path):
    from priorauth.run import resume

    g, config, _ = paused
    ask(g, config, "Covered?", client=FakeGemini([_answer("Yes.", ["F2"])]))
    ask(g, config, "Signed?", client=FakeGemini([_answer("Yes.", ["C2.1"])]))
    s = resume(g, config, ApprovalDecision.APPROVED, "reviewer-1")
    assert s.approval.decision is ApprovalDecision.APPROVED
    assert len(s.reviewer_chat) == 4
    assert (tmp_path / "runs" / "case_001" / "letter.txt").exists()
