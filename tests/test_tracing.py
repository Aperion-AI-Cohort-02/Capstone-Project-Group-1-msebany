"""priorauth.tracing: graph runs are traced with the case state masked.

A whole run (to the approval gate, then the reviewer's decision) goes through the real
service path with a masking client whose network calls are replaced by a recorder, so the
check is on what would be sent. Offline: nothing leaves the process.
"""

import json

import pytest

pytest.importorskip("langgraph")
pytest.importorskip("langsmith")

from conftest import AS_OF, CASE_001

from priorauth import tracing
from priorauth.agents.graph import build_graph
from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import (
    ApprovalDecision,
    CaseDocument,
    DocumentType,
    Fact,
    ReviewerMessage,
    SourceRef,
)
from priorauth.service import runs

DOC_TEXT = "Patient reports low back pain radiating to the left leg since March."
NOTE = "Checked the PT dates against the referral."


def _intake_with_text(case_dir: str):
    """oracle_intake, with document text (the oracle leaves it empty)."""
    docs, facts = oracle_intake(case_dir)
    return [d.model_copy(update={"text": DOC_TEXT}) for d in docs], facts


def _recording_client():
    client = tracing.make_masking_client(
        api_key="test", api_url="http://127.0.0.1:9", auto_batch_tracing=False
    )
    client.sent = []
    client._create_run = lambda run, **kw: client.sent.append(run)
    client._update_run = lambda run, **kw: client.sent.append(run)
    return client


@pytest.fixture
def traced_run(tmp_path, monkeypatch):
    """A whole case run traced with a recording masking client: (sent runs, final state)."""
    from langsmith import tracing_context

    # Any client other than the recorder (a fallback default tracer) can reach nothing.
    monkeypatch.setenv("LANGSMITH_ENDPOINT", "http://127.0.0.1:9")
    monkeypatch.setenv("LANGSMITH_API_KEY", "test")
    rec = _recording_client()
    monkeypatch.setattr(tracing, "masking_client", lambda: rec)
    graph = build_graph(intake_fn=_intake_with_text, output_dir=tmp_path, use_gemini=False)
    with tracing_context(enabled=True):
        config, _ = runs.prepare(graph, CASE_001, AS_OF)
        state = runs.resume(graph, config, ApprovalDecision.APPROVED, "Dana Reviewer", NOTE)
    assert len(rec.sent) > 20  # the graph runs went through the masking client
    return rec.sent, state


def test_graph_runs_send_no_case_text(traced_run):
    sent, state = traced_run
    blob = json.dumps(sent, default=str)
    quote = next(f.source.quote for f in state.facts if f.source.quote)
    member_id = next(f.value for f in state.facts if f.name == "member_id")
    secrets = {
        "document text": DOC_TEXT,
        "fact value": str(member_id),
        "quote": quote,
        "letter": state.packet.letter_text[40:100],
        "claim": state.packet.claims[0].text,
        "rationale": state.readiness.criteria[0].rationale,
        "reviewer": "Dana Reviewer",
        "note": NOTE,
    }
    leaked = [name for name, text in secrets.items() if text in blob]
    assert leaked == []


def test_graph_runs_keep_the_structure(traced_run):
    sent, state = traced_run
    names = {r.get("name") for r in sent}
    assert {"prepare_case", "review_decision", "intake_documents", "await_approval"} <= names
    blob = json.dumps(sent, default=str)
    # statuses, routes, steps, file names and clause ids stay readable
    assert state.readiness.criteria[0].status.value in blob
    assert state.packet.route.value in blob
    assert "assess_readiness" in blob
    assert state.documents[0].file in blob
    assert "member_id" in blob  # the fact's name, not its value
    assert f"[{len(DOC_TEXT)} characters hidden]" in blob
    # the approval gate's interrupt keeps only its type
    (gate,) = [r for r in sent if r.get("name") == "await_approval" and r.get("error")]
    assert gate["error"].startswith("GraphInterrupt [")


def test_mask_rules():
    doc = CaseDocument(
        file="referral.pdf", doc_type=DocumentType.REFERRAL_ORDER, text="secret text"
    )
    fact = Fact(
        name="member_id", value="1970-01-02", source=SourceRef(file="a.pdf", line=3, quote="q")
    )
    msg = ReviewerMessage(role="coordinator", content="the answer", citations=["a.pdf:3"])
    masked = tracing.mask({"documents": [doc], "facts": [fact], "chat": [msg], "n": 3})
    assert masked["documents"][0]["file"] == "referral.pdf"
    assert masked["documents"][0]["doc_type"] is DocumentType.REFERRAL_ORDER
    assert masked["documents"][0]["text"] == "[11 characters hidden]"
    assert masked["facts"][0] == {
        "name": "member_id",
        "value": "[10 characters hidden]",
        "source": {"file": "a.pdf", "page": None, "line": 3, "quote": "[1 characters hidden]"},
        "confidence": None,
    }
    assert masked["chat"][0]["content"] == "[10 characters hidden]"
    assert masked["chat"][0]["citations"] == ["a.pdf:3"]
    assert masked["n"] == 3
    # plain dicts (Gemini runs, already masked by gemini.py) pass through
    gemini_out = {"content": '{"x": 3}', "role": "assistant"}
    assert tracing.mask(gemini_out) == gemini_out


def test_mask_error_keeps_only_the_type():
    assert tracing.mask_error("ValueError('dob 1970-01-02')\nTraceback ...").startswith(
        "ValueError ["
    )
    assert "1970" not in tracing.mask_error("ValueError: dob 1970-01-02")
    assert tracing.mask_error(None) is None


def test_no_tracer_while_tracing_is_off():
    assert "callbacks" not in runs.thread_config("case_001")  # conftest: tracing off
