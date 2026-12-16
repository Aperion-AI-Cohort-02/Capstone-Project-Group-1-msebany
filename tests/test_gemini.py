import logging
import os

import pytest

pytest.importorskip("google.genai")  # agents extra

from fakes import FakeGemini
from pydantic import BaseModel

from priorauth import gemini
from priorauth.gemini import Usage, api_key, available, embed, generate_json, warn_no_key

KEY_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


@pytest.fixture(autouse=True)
def online(monkeypatch):
    """These tests check the key lookup itself, so lift the suite-wide offline switch."""
    monkeypatch.delenv(gemini.OFFLINE_ENV, raising=False)


class Answer(BaseModel):
    x: int


@pytest.fixture
def no_key(tmp_path, monkeypatch):
    """No key in the environment and an empty working folder (so no .env)."""
    for v in KEY_VARS:
        monkeypatch.setenv(v, "")
        monkeypatch.delenv(v)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_generate_json_parses_and_counts(monkeypatch):
    monkeypatch.delenv(gemini.MODEL_ENV, raising=False)
    fake = FakeGemini(['{"x": 3}'])
    got, usage = generate_json("p", Answer, "sys", client=fake)
    assert got == Answer(x=3)
    assert (usage.input_tokens, usage.output_tokens, usage.calls) == (100, 20, 1)
    kw = fake.calls[0]
    assert kw["model"] == "gemini-3.8-flash"
    assert kw["contents"] == "p"
    cfg = kw["config"]
    assert cfg.response_mime_type == "application/json"
    assert cfg.response_json_schema == Answer.model_json_schema()
    assert cfg.temperature == 0 and cfg.system_instruction == "sys"


def test_model_override(monkeypatch):
    monkeypatch.setenv(gemini.MODEL_ENV, "gemini-x")
    fake = FakeGemini(['{"x": 1}'])
    generate_json("p", Answer, "sys", client=fake)
    assert fake.calls[0]["model"] == "gemini-x"


def test_explicit_model_wins(monkeypatch):
    monkeypatch.setenv(gemini.MODEL_ENV, "gemini-x")
    fake = FakeGemini(['{"x": 1}'])
    generate_json("p", Answer, "sys", client=fake, model="explicit")
    assert fake.calls[0]["model"] == "explicit"


@pytest.mark.parametrize("answer", [RuntimeError("429 quota"), "not json", '{"x": "seven"}'])
def test_generate_json_swallows_errors(answer, caplog):
    with caplog.at_level(logging.WARNING, logger="priorauth.gemini"):
        got, usage = generate_json("p", Answer, "sys", client=FakeGemini([answer]))
    assert got is None
    assert usage.calls == 1  # a failed call still counts
    assert caplog.records  # and the reason is logged


class _ThinkingClient:
    """A client whose answer reports thinking tokens and a finish reason, like Gemini 3."""

    def __init__(self, text: str, finish: str = "STOP", thoughts: int = 3800):
        from types import SimpleNamespace

        self.calls: list[dict] = []
        response = SimpleNamespace(
            text=text,
            candidates=[SimpleNamespace(finish_reason=SimpleNamespace(name=finish))],
            usage_metadata=SimpleNamespace(
                prompt_token_count=100, candidates_token_count=150, thoughts_token_count=thoughts
            ),
        )
        self.models = SimpleNamespace(
            generate_content=lambda **kw: self.calls.append(kw) or response
        )


def test_generate_json_asks_for_low_thinking():
    """Thinking tokens share max_output_tokens with the answer: deep thinking cut JSON
    answers off mid-string (the draft failed about half the time on case_001)."""
    from google.genai import types

    fake = FakeGemini(['{"x": 1}'])
    generate_json("p", Answer, "sys", client=fake)
    thinking = fake.calls[0]["config"].thinking_config
    assert thinking is not None and thinking.thinking_level == types.ThinkingLevel.LOW


def test_usage_counts_thinking_tokens_as_output():
    got, usage = generate_json("p", Answer, "sys", client=_ThinkingClient('{"x": 2}'))
    assert got == Answer(x=2)
    assert (usage.input_tokens, usage.output_tokens) == (100, 150 + 3800)


def test_answer_cut_off_at_the_token_limit_says_so(caplog):
    client = _ThinkingClient('{"x": ', finish="MAX_TOKENS")
    with caplog.at_level(logging.WARNING, logger="priorauth.gemini"):
        got, usage = generate_json("p", Answer, "sys", client=client)
    assert got is None and usage.calls == 1
    assert usage.output_tokens == 150 + 3800  # a cut-off answer still counts in full
    assert "cut off at the output-token limit" in caplog.text
    assert "json_invalid" not in caplog.text


def test_embed():
    fake = FakeGemini(vectors=lambda t: [float(len(t)), 1.0])
    vectors, usage = embed(["a", "bb"], client=fake)
    assert vectors == [[1.0, 1.0], [2.0, 1.0]]
    assert usage.calls == 1
    assert fake.calls[0]["model"] == "gemini-embedding-001"


def test_embed_failure_returns_none():
    def down(text):
        raise RuntimeError("service down")

    vectors, usage = embed(["a"], client=FakeGemini(vectors=down))
    assert vectors is None and usage.calls == 1


def test_embed_empty_makes_no_call():
    fake = FakeGemini(vectors=lambda t: [1.0])
    assert embed([], client=fake) == ([], Usage())
    assert fake.calls == []


def test_api_key_from_env_then_dotenv(no_key, monkeypatch):
    (no_key / ".env").write_text("GEMINI_API_KEY=k1\nLANGSMITH_TRACING=true\n", encoding="utf-8")
    monkeypatch.delenv("LANGSMITH_TRACING", raising=False)
    assert api_key() == "k1"
    assert "LANGSMITH_TRACING" not in os.environ  # .env is read, never loaded
    monkeypatch.setenv("GOOGLE_API_KEY", "k2")
    assert api_key() == "k2"  # the environment beats .env
    monkeypatch.setenv("GEMINI_API_KEY", "k3")
    assert api_key() == "k3"  # and GEMINI_API_KEY beats GOOGLE_API_KEY


def test_available_false_without_key(no_key):
    assert api_key() is None
    assert available() is False


def test_available_true_with_key(no_key, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    assert available() is True


def test_warn_no_key_once(caplog, monkeypatch):
    monkeypatch.setattr(gemini, "_warned", set())
    with caplog.at_level(logging.WARNING, logger="priorauth.gemini"):
        warn_no_key("intake")
        warn_no_key("intake")
        warn_no_key("policy")
    assert len(caplog.records) == 2


def test_usage_add_and_total():
    u = Usage(1, 2, 1)
    assert u.add(Usage(10, 20, 2)) is u
    assert (u.input_tokens, u.output_tokens, u.calls, u.total) == (11, 22, 3, 33)


def test_offline_switch_hides_the_key(no_key, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv(gemini.OFFLINE_ENV, "1")
    assert api_key() is None and available() is False


# --- Tracing: prompts masked, answers masked unless opted in, embeddings as counts -------

DOC = "Member ID: CRH015427321\nDOB: 1961-04-02\nLow back pain for 8 weeks"


def _recording_langsmith_client():
    """A LangSmith client that records what would be sent instead of sending it."""
    from langsmith import Client

    class Recording(Client):
        def __init__(self):
            super().__init__(api_key="test", api_url="http://127.0.0.1:9", auto_batch_tracing=False)
            self.sent: list[dict] = []

        def create_run(self, **kw):
            self.sent.append(kw)

        def update_run(self, run_id, **kw):
            self.sent.append({"id": run_id, **kw})

        def runs(self, name: str) -> list[dict]:
            """Each run called name, its create and update payloads merged."""
            ids = {str(kw.get("id")) for kw in self.sent if kw.get("name") == name}
            merged: dict[str, dict] = {}
            for kw in self.sent:
                if str(kw.get("id")) in ids:
                    merged.setdefault(str(kw["id"]), {}).update({k: v for k, v in kw.items() if v})
            return list(merged.values())

    return Recording()


def _traced_inside_a_langchain_run(fn):
    """Run fn inside a LangChain runnable traced by a recording client, the way a graph
    node runs, so the Gemini run is a child sent with the tracer's client."""
    pytest.importorskip("langsmith")
    from langchain_core.runnables import RunnableLambda
    from langchain_core.tracers import LangChainTracer
    from langsmith import tracing_context

    rec = _recording_langsmith_client()
    with tracing_context(enabled=True):
        tracer = LangChainTracer(client=rec)
        RunnableLambda(lambda _: fn()).invoke(None, config={"callbacks": [tracer]})
    return rec


def test_traced_generate_content_masks_the_prompt_inside_a_graph_node():
    fake = FakeGemini(['{"x": 3}'])
    rec = _traced_inside_a_langchain_run(
        lambda: generate_json(DOC, Answer, "sys", client=fake, trace_answer=True)
    )

    assert fake.calls[0]["contents"] == DOC  # Gemini itself gets the real prompt
    (run,) = rec.runs("gemini.generate_content")
    assert run["run_type"] == "llm"
    sent = repr(rec.sent)
    assert "CRH015427321" not in sent and "Low back pain" not in sent
    assert run["inputs"]["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": f"[{len(DOC)} characters hidden]"},
    ]
    assert run["outputs"]["content"] == '{"x": 3}'  # visible: the caller opted in
    assert run["outputs"]["usage_metadata"] == {
        "input_tokens": 100,
        "output_tokens": 20,
        "total_tokens": 120,
    }
    assert run["extra"]["metadata"]["ls_model_name"] == "gemini-3.8-flash"


class Said(BaseModel):
    text: str


def test_traced_generate_content_hides_the_answer_by_default():
    """Drafts, intake facts and reviewer answers are case data: hidden unless opted in."""
    said = '{"text": "Member ID: CRH015427321"}'
    fake = FakeGemini([said])
    got = []
    rec = _traced_inside_a_langchain_run(
        lambda: got.append(generate_json(DOC, Said, "sys", client=fake))
    )

    assert got[0][0] == Said(text="Member ID: CRH015427321")  # the caller gets it all
    (run,) = rec.runs("gemini.generate_content")
    assert "CRH015427321" not in repr(rec.sent)
    assert run["outputs"]["content"] == f"[{len(said)} characters hidden]"
    assert run["outputs"]["usage_metadata"]["total_tokens"] == 120


def _case_001_state():
    from conftest import AS_OF, CASE_001

    from priorauth.intake.oracle import oracle_intake
    from priorauth.rules.engine import assess
    from priorauth.schemas import CaseState

    documents, facts = oracle_intake(CASE_001 / "documents")
    return CaseState(
        case_id="case_001",
        case_dir=str(CASE_001 / "documents"),
        as_of=AS_OF,
        documents=documents,
        facts=facts,
        readiness=assess(facts, documents, AS_OF),
    )


def test_traced_draft_answer_is_hidden_and_coordinator_answer_visible():
    """The leak seen in a real trace: the Gemini draft's answer held the member's name and
    ID. The draft keeps the default (hidden); the coordinator opts in."""
    from priorauth.agents.coordinator import gemini_next_step
    from priorauth.agents.gemini_packet import Draft, DraftClaim, gemini_draft

    s = _case_001_state()
    member_id = next(f.value for f in s.facts if f.name == "member_id")
    draft = Draft(claims=[DraftClaim(text=f"Member ID {member_id}.", facts=[], clauses=[])])
    rec = _traced_inside_a_langchain_run(
        lambda: gemini_draft(s, client=FakeGemini([draft.model_dump_json()]))
    )
    (run,) = rec.runs("gemini.generate_content")
    # The Gemini run only: the test's wrapper run returns the Packet itself (in the graph,
    # node outputs are masked by tracing's client, tested in test_tracing.py).
    assert str(member_id) not in repr(run)
    assert run["outputs"]["content"].endswith("characters hidden]")

    no_draft = s.model_copy(update={"packet": None})
    choice = '{"next_step": "draft_packet", "reason": "ready to draft"}'
    rec = _traced_inside_a_langchain_run(
        lambda: gemini_next_step(no_draft, client=FakeGemini([choice]))
    )
    (run,) = rec.runs("gemini.generate_content")
    assert run["outputs"]["content"] == choice


def test_traced_embed_sends_only_model_and_counts():
    fake = FakeGemini(vectors=lambda t: [1.0, 2.0, 3.0])
    rec = _traced_inside_a_langchain_run(lambda: embed(["policy text a", "b"], client=fake))

    (run,) = rec.runs("gemini.embed")
    assert run["run_type"] == "embedding"
    assert run["inputs"] == {"model": "gemini-embedding-001", "texts": 2}
    assert run["outputs"] == {"vectors": 2, "dimensions": 3}


def test_generate_trace_inputs_hide_unexpected_prompt_shapes():
    shown = gemini._generate_trace_inputs({"prompt": [DOC], "model": "m", "config": None})
    assert "CRH015427321" not in repr(shown)
