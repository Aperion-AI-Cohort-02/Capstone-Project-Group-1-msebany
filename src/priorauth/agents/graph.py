r"""The LangGraph workflow: Case Coordinator, worker steps and the approval gate.

    coordinator --> intake_documents --+
         ^      --> search_policy -----+
         |      --> assess_readiness --+--> back to coordinator
         |      --> draft_packet ------+
         |      --> qa_packet ---------+
         |      --> await_approval --(approved)--> save_packet --> END
         |                         \--(otherwise)--> END
         +----- --> finish --> END   (stops without saving anything)

Safety by construction:
  * save_packet is reachable ONLY from await_approval, and only after the reviewer approves.
    The coordinator has no route to it.
  * await_approval pauses the graph with interrupt(); only a person resumes it.
  * The coordinator picks from the fixed NextStep list and is stopped by RunGuards:
    steps, tokens (every Gemini call's tokens are added to guards.tokens_used) and active
    run time (measured outside the state, per thread; time paused for approval not counted).
    The guards are checked only by the coordinator, so they never block save_packet after
    the reviewer approved.
  * save_packet is the only node that writes: the packet files (letter, JSON and the
    packet.pdf from agents/packet_pdf.py) through priorauth.storage (local folders or Vercel
    Blob) and, if a Database is given, its metadata rows.

The coordinator is the Gemini coordinator (agents/coordinator.py), limited to valid steps and
falling back to the fixed rule router, which is also the baseline and the no-key path.

Letters: with Gemini on, Gemini drafts (gemini_packet.py) and QA judges. After
GEMINI_QA_ATTEMPTS Gemini letters have failed QA, the template (packet.py) drafts the next
attempt, so a run that keeps getting bad letters still ends with a QA-checked letter for the
reviewer instead of stopping. QA checks the template like any other letter.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from priorauth import schemas
from priorauth.agents.coordinator import gemini_next_step, rule_next_step
from priorauth.agents.gemini_packet import gemini_draft
from priorauth.agents.packet import draft_packet
from priorauth.agents.packet_pdf import doc_names, render_packet_pdf
from priorauth.agents.qa import qa_check
from priorauth.config import Settings
from priorauth.gemini import Usage, available, warn_no_key
from priorauth.intake.tool import intake_with_stats
from priorauth.policy.search import clauses_for_case
from priorauth.risk.model import score as risk_score
from priorauth.rules.engine import assess
from priorauth.schemas import (
    Approval,
    ApprovalDecision,
    CaseDocument,
    CaseState,
    Fact,
    NextStep,
)
from priorauth.storage import LocalStorage, Storage

if TYPE_CHECKING:  # storage.db needs sqlalchemy; only callers that pass a Database have it
    from priorauth.storage.db import Database

IntakeFn = Callable[[str], tuple[list[CaseDocument], list[Fact]]]
DEFAULT_OUTPUT_DIR = Path("runs")
_log = logging.getLogger(__name__)

# Checkpoints may only rebuild our own schema classes (an allow-list, not pickle).
_SCHEMA_TYPES = [
    ("priorauth.schemas", name)
    for name, obj in vars(schemas).items()
    if isinstance(obj, type) and obj.__module__ == "priorauth.schemas"
]

# Gemini letters that may fail QA before the template drafts instead (see module docstring).
GEMINI_QA_ATTEMPTS = 2


def _serde() -> JsonPlusSerializer:
    return JsonPlusSerializer(allowed_msgpack_modules=_SCHEMA_TYPES)


CheckpointerKind = Literal["auto", "postgres", "sqlite", "memory"]
CHECKPOINTS_FILE = "review_checkpoints.sqlite"  # the SQLite default, under Settings.cache_dir


def make_checkpointer(
    kind: CheckpointerKind | None = None,
    *,
    sqlite_path: Path | None = None,
    database_url: str | None = None,
    settings: Settings | None = None,
) -> BaseCheckpointSaver:
    """The checkpointer for a graph, chosen by kind (default Settings.checkpointer):

    auto     -> Postgres when DATABASE_URL is set, else SQLite under Settings.cache_dir
    postgres -> PostgresSaver on database_url or DATABASE_URL
    sqlite   -> SqliteSaver on sqlite_path or cache_dir/review_checkpoints.sqlite
    memory   -> InMemorySaver (lost on exit; unit tests set PRIORAUTH_CHECKPOINTER=memory)

    Postgres and SQLite let a run paused for approval survive a restart. All three use the
    same allow-list serializer. Persistent savers run .setup() here (it only adds missing
    tables), so call this once at startup and keep the saver. A fresh Settings() by
    default, like gemini.py, so a test's environment is always seen."""
    s = settings or Settings()
    kind = kind or s.checkpointer
    url = database_url or (s.database_url.get_secret_value() if s.database_url else None)
    if kind == "auto":
        kind = "postgres" if url else "sqlite"
    if kind == "memory":
        return InMemorySaver(serde=_serde())
    if kind == "sqlite":
        return make_sqlite_checkpointer(sqlite_path or s.cache_dir / CHECKPOINTS_FILE)
    if kind == "postgres":
        if not url:
            raise ValueError("the postgres checkpointer needs DATABASE_URL")
        return make_postgres_checkpointer(url)
    raise ValueError(f"unknown checkpointer {kind!r}")


def make_sqlite_checkpointer(path: Path):
    """Checkpoints in a SQLite file, so a run paused for approval survives a restart.
    Same allow-list serializer as the in-memory one."""
    import sqlite3

    from langgraph.checkpoint.sqlite import SqliteSaver

    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: Streamlit calls from several threads; SqliteSaver locks.
    saver = SqliteSaver(sqlite3.connect(str(path), check_same_thread=False), serde=_serde())
    saver.setup()
    return saver


def libpq_url(url: str) -> str:
    """psycopg takes postgres:// or postgresql://, not SQLAlchemy's +driver form."""
    scheme, sep, rest = url.partition("://")
    if sep and scheme.startswith(("postgres+", "postgresql+")):
        return "postgresql://" + rest
    return url


def make_postgres_checkpointer(url: str):
    """Checkpoints in Postgres (DATABASE_URL), for servers without a lasting disk.

    The sync PostgresSaver, not AsyncPostgresSaver: the graph runs synchronously (in a
    worker thread for service/runs.py's async events), and the async saver's sync methods
    only work while its event loop runs in another thread. A small pool, because the
    review screen and the API call from several threads. The connection options are the
    ones PostgresSaver requires: autocommit (setup's tables are committed), dict_row (it
    reads columns by name) and prepare_threshold=0 (as its own from_conn_string). The URL
    is never logged."""
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(
        libpq_url(url),
        min_size=1,
        max_size=4,
        open=True,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    saver = PostgresSaver(pool, serde=_serde())
    saver.setup()
    return saver


def close_checkpointer(checkpointer: BaseCheckpointSaver) -> None:
    """Close a persistent saver's connection or pool (a no-op for InMemorySaver)."""
    conn = getattr(checkpointer, "conn", None)
    if conn is not None:
        conn.close()


def _add_tokens(s: CaseState, usage: Usage) -> schemas.RunGuards:
    return s.guards.model_copy(update={"tokens_used": s.guards.tokens_used + usage.total})


# Kept under its old name for existing callers and tests.
choose_next_step = rule_next_step


def _now() -> float:
    """The run clock (tests replace it instead of sleeping)."""
    return time.monotonic()


class _RunClock:
    """Active run time per LangGraph thread, kept outside the state (RunGuards has no start
    time). Time paused at the approval interrupt is not counted."""

    def __init__(self) -> None:
        self._runs: dict[str, dict] = {}

    def start(self, thread: str) -> None:
        self._runs[thread] = {"start": _now(), "paused": 0.0, "paused_at": None}

    def elapsed(self, thread: str) -> float:
        if thread not in self._runs:  # e.g. a checkpoint restored in a new process
            self.start(thread)
        r = self._runs[thread]
        now = _now()
        pausing = now - r["paused_at"] if r["paused_at"] is not None else 0.0
        return now - r["start"] - r["paused"] - pausing

    def pause(self, thread: str) -> None:
        r = self._runs.get(thread)
        if r is not None and r["paused_at"] is None:  # the node re-runs on resume: keep first
            r["paused_at"] = _now()

    def resume(self, thread: str) -> None:
        r = self._runs.get(thread)
        if r is not None and r["paused_at"] is not None:
            r["paused"] += _now() - r["paused_at"]
            r["paused_at"] = None


def _thread(config: RunnableConfig | None) -> str:
    return str(((config or {}).get("configurable") or {}).get("thread_id", ""))


def _packet_pdf(s: CaseState, db: Database | None) -> bytes | None:
    """The packet PDF for save_packet, or None if it cannot be rendered (e.g. reportlab is
    not installed): approval must not fail for it, and GET /packet.pdf renders one then."""
    try:
        names = doc_names(db.list_documents(s.case_id)) if db is not None else {}
        return render_packet_pdf(s.case_id, s.packet, s.readiness, s.approval, doc_names=names)
    except Exception as e:  # noqa: BLE001 - logged by type only, never case data
        _log.warning("packet PDF not rendered for %s: %s", s.case_id, type(e).__name__)
        return None


def build_graph(
    intake_fn: IntakeFn | None = None,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    checkpointer=None,
    use_gemini: bool | Literal["auto"] = "auto",
    client=None,
    storage: Storage | None = None,
    db: Database | None = None,
):
    """The compiled workflow.

    use_gemini: True = Gemini coordinator, intake gap-filling and hybrid policy search;
    False = rules only (the baseline); "auto" = Gemini when a client is given or a key is
    available, else rules (one warning). intake_fn=None means the real intake tool; a custom
    intake_fn returns (documents, facts).

    storage: where an approved packet is saved; None = LocalStorage(runs_dir=output_dir),
    chosen explicitly so a blob token in .env never redirects a test run. Entry points pass
    priorauth.storage.get_storage(). db: optional run metadata (priorauth.storage.db).

    checkpointer: None = make_checkpointer() (Settings.checkpointer: Postgres with
    DATABASE_URL, else SQLite; memory in unit tests). Pass make_checkpointer("memory") for
    one-off runs that must never touch a shared store.
    """
    use = (client is not None or available()) if use_gemini == "auto" else bool(use_gemini)
    if not use and use_gemini == "auto":
        warn_no_key("coordinator")
    clock = _RunClock()
    store: Storage = storage if storage is not None else LocalStorage(runs_dir=output_dir)

    def coordinator(s: CaseState, config: RunnableConfig) -> dict:
        thread = _thread(config)
        if s.guards.steps_taken == 0:  # a new run: start its clock
            clock.start(thread)
        elapsed = clock.elapsed(thread)
        if use:
            step, reason, usage = gemini_next_step(s, client=client, elapsed_seconds=elapsed)
        else:
            (step, reason), usage = rule_next_step(s, elapsed_seconds=elapsed), Usage()
        update = {
            "next_step": step,
            "step_history": [*s.step_history, step],
            "guards": s.guards.model_copy(
                update={
                    "steps_taken": s.guards.steps_taken + 1,
                    "tokens_used": s.guards.tokens_used + usage.total,
                }
            ),
        }
        if reason:
            update["errors"] = [*s.errors, reason]
        return update

    def intake_documents(s: CaseState) -> dict:
        if intake_fn is not None:
            documents, facts = intake_fn(s.case_dir)
            return {"documents": documents, "facts": facts}
        documents, facts, stats = intake_with_stats(s.case_dir, use_llm=use, client=client)
        usage = Usage(
            input_tokens=getattr(stats, "input_tokens", 0),
            output_tokens=getattr(stats, "output_tokens", 0),
        )
        return {"documents": documents, "facts": facts, "guards": _add_tokens(s, usage)}

    def search_policy(s: CaseState) -> dict:
        clauses, usage = clauses_for_case(s, client=client, use_embeddings=use)
        return {"policy_clauses": clauses, "guards": _add_tokens(s, usage)}

    def assess_readiness(s: CaseState) -> dict:
        readiness = assess(s.facts, s.documents, s.as_of)
        # Return-risk is advisory: score() returns None (never raises) without the ml extra.
        risk = risk_score(readiness, s.facts, s.documents)
        return {"readiness": readiness.model_copy(update={"risk": risk})}

    def draft(s: CaseState) -> dict:
        # A fresh draft has qa=None, so the coordinator sends it to QA next.
        if not use:
            return {"packet": draft_packet(s)}
        failed = s.packet if s.packet and s.packet.qa and not s.packet.qa.passed else None
        if failed is not None and failed.qa.attempt >= GEMINI_QA_ATTEMPTS:
            return {"packet": draft_packet(s)}  # Gemini failed QA too often: no more calls
        packet, usage = gemini_draft(s, previous=failed, client=client)
        # A failed Gemini call: the template drafts this attempt; QA judges either way.
        return {"packet": packet or draft_packet(s), "guards": _add_tokens(s, usage)}

    def qa_packet(s: CaseState) -> dict:
        # Attempt number = how many times QA has been chosen so far (the coordinator
        # has already appended this visit to step_history).
        attempt = sum(1 for x in s.step_history if x is NextStep.QA_PACKET)
        report = qa_check(s.packet, s.facts, attempt=attempt, as_of=s.as_of)
        return {"packet": s.packet.model_copy(update={"qa": report})}

    def await_approval(s: CaseState, config: RunnableConfig) -> dict:
        clock.pause(_thread(config))  # waiting for the reviewer is not run time
        answer = interrupt(
            {
                "case_id": s.case_id,
                "route": s.packet.route,
                "letter": s.packet.letter_text,
                "qa_passed": s.packet.qa.passed,
            }
        )
        clock.resume(_thread(config))
        return {
            "approval": Approval(
                decision=ApprovalDecision(answer["decision"]),
                reviewer=answer.get("reviewer"),
                note=answer.get("note"),
                decided_at=datetime.now(),
            )
        }

    def save_packet(s: CaseState) -> dict:
        if s.approval.decision is not ApprovalDecision.APPROVED:  # defence in depth
            raise RuntimeError("refusing to save a packet that is not approved")
        files = {
            "letter.txt": s.packet.letter_text,
            "packet.json": s.packet.model_dump_json(indent=2),
            "readiness.json": s.readiness.model_dump_json(indent=2),
            "approval.json": json.dumps(s.approval.model_dump(mode="json"), indent=2),
        }
        data = {name: text.encode("utf-8") for name, text in files.items()}
        pdf = _packet_pdf(s, db)
        if pdf is not None:
            data["packet.pdf"] = pdf
        location = store.save_packet_files(s.case_id, data)
        if db is not None:
            db.save_packet_record(s.case_id, s.packet, s.readiness, location)
            db.add_approval(s.case_id, s.approval)
        return {}

    def finish(s: CaseState) -> dict:
        return {}

    g = StateGraph(CaseState)
    g.add_node("coordinator", coordinator)
    g.add_node(NextStep.INTAKE_DOCUMENTS.value, intake_documents)
    g.add_node(NextStep.SEARCH_POLICY.value, search_policy)
    g.add_node(NextStep.ASSESS_READINESS.value, assess_readiness)
    g.add_node(NextStep.DRAFT_PACKET.value, draft)
    g.add_node(NextStep.QA_PACKET.value, qa_packet)
    g.add_node(NextStep.AWAIT_APPROVAL.value, await_approval)
    g.add_node(NextStep.FINISH.value, finish)
    g.add_node("save_packet", save_packet)

    g.add_edge(START, "coordinator")
    workers = [
        NextStep.INTAKE_DOCUMENTS,
        NextStep.SEARCH_POLICY,
        NextStep.ASSESS_READINESS,
        NextStep.DRAFT_PACKET,
        NextStep.QA_PACKET,
    ]
    g.add_conditional_edges(
        "coordinator",
        lambda s: s.next_step.value,
        {step.value: step.value for step in [*workers, NextStep.AWAIT_APPROVAL, NextStep.FINISH]},
    )
    for step in workers:
        g.add_edge(step.value, "coordinator")
    g.add_conditional_edges(
        NextStep.AWAIT_APPROVAL.value,
        lambda s: "save" if s.approval.decision is ApprovalDecision.APPROVED else "end",
        {"save": "save_packet", "end": END},
    )
    g.add_edge("save_packet", END)
    g.add_edge(NextStep.FINISH.value, END)
    return g.compile(checkpointer=checkpointer or make_checkpointer())
