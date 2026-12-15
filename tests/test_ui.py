"""The Streamlit review screen, run headless with AppTest against tmp paths and oracle intake."""

import functools
import json
from pathlib import Path

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("langgraph.checkpoint.sqlite")

import streamlit as st
from conftest import AS_OF, CASE_001
from fakes import FakeGemini
from streamlit.testing.v1 import AppTest

from priorauth import service
from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import ApprovalDecision

APP = str(Path(__file__).resolve().parents[1] / "src" / "priorauth" / "ui" / "app.py")
TIMEOUT = 60


def _new_app():
    return AppTest.from_file(APP, default_timeout=TIMEOUT)


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    """The app with ReviewService pointed at tmp paths and oracle intake (no OCR, no key).
    Calls to decide are recorded on app.decided."""
    decided = []
    real_decide = service.ReviewService.decide

    def decide(self, *a, **kw):
        decided.append(a)
        return real_decide(self, *a, **kw)

    monkeypatch.setattr(service.ReviewService, "decide", decide)

    def _make(client=None):
        monkeypatch.setattr(
            service,
            "ReviewService",
            functools.partial(
                service.ReviewService,
                cases_dir=CASE_001.parent,
                checkpoint_path=tmp_path / "cp.sqlite",
                output_dir=tmp_path / "runs",
                intake_fn=oracle_intake,
                use_gemini=False,
                client=client,
            ),
        )
        st.cache_resource.clear()  # get_service() must build the patched service
        at = _new_app()
        at.decided = decided
        at.out = tmp_path / "runs"
        return at

    yield _make
    st.cache_resource.clear()  # close nothing over tmp paths for the next test


def _prepare(at):
    at.run()
    at.selectbox(key="case").select("case_001").run()
    at.button(key="prepare").click().run()
    assert not at.exception, at.exception
    return at


def _text(at) -> str:
    parts = [m.value for m in at.markdown] + [c.value for c in at.caption]
    parts += [str(m.value) for m in at.metric] + [m.label for m in at.metric]
    parts += [x.value for x in at.success] + [x.value for x in at.info]
    return "\n".join(parts)


def test_renders_without_a_run(make_app):
    app = make_app()
    app.run()
    assert not app.exception
    assert "case_001" in app.selectbox(key="case").options
    assert "approve" not in [b.key for b in app.button]  # no decision without a run
    assert "not been prepared" in _text(app)


def test_date_defaults_to_the_case_date(make_app):
    app = make_app()
    app.run()
    app.selectbox(key="case").select("case_001").run()
    assert app.date_input(key="as_of").value == AS_OF


def test_prepare_shows_route_and_checklist(make_app):
    app = _prepare(make_app())
    text = _text(app)
    assert "standard" in text.lower()
    for c in ("C1", "C2", "C3", "C4", "C5", "C6", "C7"):
        assert c in text
    assert "met" in text.lower()
    assert not app.out.exists()  # nothing saved before approval


def test_approve_calls_decide_and_saves(make_app):
    app = _prepare(make_app())
    app.text_input(key="reviewer").set_value("reviewer-1")
    app.button(key="approve").click().run()
    assert not app.exception, app.exception
    [args] = app.decided
    assert args[0] == "case_001"
    assert ApprovalDecision(args[1]) is ApprovalDecision.APPROVED
    assert args[2] == "reviewer-1"
    assert list(app.out.rglob("letter.txt"))
    assert "Saved" in _text(app)


def test_decision_needs_a_reviewer_name(make_app):
    app = _prepare(make_app())
    app.button(key="reject").click().run()
    assert app.decided == []
    assert app.error


def test_reject_saves_nothing(make_app):
    app = _prepare(make_app())
    app.text_input(key="reviewer").set_value("reviewer-1")
    app.button(key="reject").click().run()
    assert len(app.decided) == 1
    assert not app.out.exists()


def test_reviewer_chat(make_app):
    fake = FakeGemini([json.dumps({"answer": "Therapy lasted six weeks.", "citations": ["C4.1"]})])
    app = _prepare(make_app(client=fake))
    app.text_input(key="question").set_value("Why is C4 met?")
    app.button(key="ask").click().run()
    assert not app.exception, app.exception
    text = _text(app)
    assert "Therapy lasted six weeks." in text
    assert "CRHP-RAD-014 §C4.1" in text
    assert app.decided == []  # a question never decides


def test_prepared_case_reopens_after_a_restart(make_app):
    _prepare(make_app())
    st.cache_resource.clear()  # a restart: a new service on the same checkpoint file
    fresh = _new_app().run()
    fresh.selectbox(key="case").select("case_001").run()
    assert not fresh.exception
    assert "approve" in [b.key for b in fresh.button]  # still waiting for a decision
