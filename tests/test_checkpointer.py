"""agents/graph.make_checkpointer: which saver is chosen, and paused runs surviving a restart.

The restart test runs on SQLite always, and on Postgres when PRIORAUTH_TEST_DATABASE_URL is
set (CI sets it to a Postgres service container). A test-only name, so no other test ever
sees a DATABASE_URL.
"""

import asyncio
import os

import pytest

pytest.importorskip("langgraph")

from conftest import AS_OF, CASE_001

from priorauth.agents import graph as graph_mod
from priorauth.agents.graph import build_graph, close_checkpointer, libpq_url, make_checkpointer
from priorauth.config import Settings
from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import ApprovalDecision
from priorauth.service import runs

CASE_ID = CASE_001.name
SAVED_FILES = {"letter.txt", "packet.json", "readiness.json", "approval.json", "packet.pdf"}
POSTGRES_URL_ENV = "PRIORAUTH_TEST_DATABASE_URL"


def settings(tmp_path, **kw) -> Settings:
    return Settings(_env_file=None, cache_dir=tmp_path, **kw)


def test_memory(tmp_path):
    from langgraph.checkpoint.memory import InMemorySaver

    cp = make_checkpointer("memory", settings=settings(tmp_path))
    assert isinstance(cp, InMemorySaver)


def test_unit_tests_default_to_memory():
    """conftest sets PRIORAUTH_CHECKPOINTER=memory, so build_graph's default stays in memory."""
    from langgraph.checkpoint.memory import InMemorySaver

    assert isinstance(make_checkpointer(), InMemorySaver)


def test_auto_without_database_url_is_sqlite_under_cache_dir(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from langgraph.checkpoint.sqlite import SqliteSaver

    cp = make_checkpointer("auto", settings=settings(tmp_path))
    try:
        assert isinstance(cp, SqliteSaver)
        assert (tmp_path / graph_mod.CHECKPOINTS_FILE).exists()
    finally:
        graph_mod.close_checkpointer(cp)


def test_setting_picks_the_kind(tmp_path):
    pytest.importorskip("langgraph.checkpoint.sqlite")
    from langgraph.checkpoint.sqlite import SqliteSaver

    s = settings(tmp_path, checkpointer="sqlite", database_url="postgresql://u:p@h/db")
    cp = make_checkpointer(settings=s)  # sqlite chosen even though DATABASE_URL is set
    try:
        assert isinstance(cp, SqliteSaver)
    finally:
        graph_mod.close_checkpointer(cp)


def test_auto_with_database_url_is_postgres(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(graph_mod, "make_postgres_checkpointer", lambda url: seen.append(url))
    make_checkpointer("auto", settings=settings(tmp_path, database_url="postgresql://u:p@h/db"))
    assert seen == ["postgresql://u:p@h/db"]


def test_postgres_needs_a_url(tmp_path):
    with pytest.raises(ValueError, match="DATABASE_URL"):
        make_checkpointer("postgres", settings=settings(tmp_path))


@pytest.mark.parametrize(
    "url, expected",
    [
        ("postgresql://u:p@h:5432/db", "postgresql://u:p@h:5432/db"),
        ("postgres://u:p@h/db", "postgres://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql://u:p@h/db"),
        ("postgres+psycopg2://u:p@h/db", "postgresql://u:p@h/db"),
    ],
)
def test_libpq_url(url, expected):
    assert libpq_url(url) == expected


@pytest.fixture(params=["sqlite", "postgres"])
def open_saver(request, tmp_path):
    """Opens a new saver on the same store each time it is called, as a new process would."""
    if request.param == "sqlite":
        pytest.importorskip("langgraph.checkpoint.sqlite")
        path = tmp_path / "cp.sqlite"
        return lambda: make_checkpointer("sqlite", sqlite_path=path)
    url = os.environ.get(POSTGRES_URL_ENV)
    if not url:
        pytest.skip(f"{POSTGRES_URL_ENV} is not set (CI sets it to a Postgres service)")
    pytest.importorskip("langgraph.checkpoint.postgres")
    return lambda: make_checkpointer("postgres", database_url=url)


def test_paused_run_survives_a_new_graph(open_saver, tmp_path):
    """Start case_001, throw the graph and its saver away, build new ones on the same store,
    and approve: the packet is saved only then."""
    out = tmp_path / "runs"

    def new_graph(saver):
        return build_graph(
            intake_fn=oracle_intake, output_dir=out, use_gemini=False, checkpointer=saver
        )

    saver = open_saver()
    saver.delete_thread(CASE_ID)  # a Postgres database may hold an earlier run
    graph = new_graph(saver)
    events = asyncio.run(_drain(runs.start(graph, CASE_001, AS_OF)))
    assert events[-1].kind == "awaiting_approval"
    assert not out.exists()
    close_checkpointer(saver)
    del graph, saver

    saver = open_saver()
    try:
        graph = new_graph(saver)
        assert runs.status(graph, CASE_ID).status == "awaiting_approval"
        state = asyncio.run(
            runs.resume_with_decision(graph, CASE_ID, ApprovalDecision.APPROVED, "Dana Reviewer")
        )
        assert state.approval.decision is ApprovalDecision.APPROVED
        assert {p.name for p in (out / CASE_ID).iterdir()} == SAVED_FILES
        assert runs.status(graph, CASE_ID).status == "finished"
    finally:
        saver.delete_thread(CASE_ID)
        close_checkpointer(saver)


async def _drain(agen) -> list:
    return [event async for event in agen]
