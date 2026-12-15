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
