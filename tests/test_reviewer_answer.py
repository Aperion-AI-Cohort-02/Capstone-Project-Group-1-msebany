"""answer_reviewer: Gemini answers with a citation in every sentence, checked by code."""

import json

from conftest import AS_OF, CASE_001
from fakes import FakeGemini

from priorauth.agents.reviewer import (
    NO_SUPPORT,
    SYSTEM,
    _trace_in,
    _trace_out,
    answer_question,
    answer_reviewer,
)
from priorauth.intake.oracle import oracle_intake
from priorauth.rules.engine import assess
from priorauth.schemas import CaseState


def _state() -> CaseState:
    documents, facts = oracle_intake(CASE_001 / "documents")
    return CaseState(
        case_id="case_001",
        case_dir=str(CASE_001 / "documents"),
        as_of=AS_OF,
        documents=documents,
        facts=facts,
        readiness=assess(facts, documents, AS_OF),
    )


def _fake(text: str) -> FakeGemini:
    return FakeGemini([json.dumps({"answer": text})])


def test_multi_sentence_answer_keeps_only_cited_sentences():
    s = _state()
    reply = answer_reviewer(
        s,
        "Why?",
        client=_fake("Coverage is active [F1][C1.1]. Approve it now. Invented [F999]."),
    )
    assert reply.source == "gemini"
    assert reply.message.content == "Coverage is active [F1][C1.1]."
    assert reply.message.citations == [
        f"F1 {s.facts[0].source.label()}",
        "CRHP-RAD-014 §C1.1",
    ]
    assert reply.check.sentences_dropped == 2 and reply.check.invalid_ids == ["F999"]


def test_empty_answer_is_unsupported():
    msg, _ = answer_question(_state(), "What colour is the sky?", client=_fake(""))
    assert msg.content == NO_SUPPORT and msg.citations == []


def test_prompt_asks_for_markers_and_lists_evidence_fact_ids():
    fake = _fake("x [F1].")
    answer_reviewer(_state(), "Why is C4 met?", client=fake)
    call = fake.calls[0]
    assert "[F12][C4.1]" in SYSTEM
    assert '"evidence_facts": [' in call["contents"]
    assert "F1" in call["contents"]
    assert "tools" not in call and getattr(call["config"], "tools", None) is None


def test_trace_shows_counts_never_text():
    s = _state()
    reply = answer_reviewer(s, "Why is C4 met?", client=_fake("Coverage is active [F1]."))
    traced = json.dumps([_trace_in({"state": s, "question": "Why is C4 met?"}), _trace_out(reply)])
    assert "Coverage" not in traced and "Why is C4" not in traced
    for f in s.facts:
        assert str(f.value) not in traced or len(str(f.value)) < 3
