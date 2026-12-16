"""Cases as the HTTP API sees them: run a stored case, decide it, read it back.

Why apart from runs.py: runs.py drives a graph from a case folder; the API's cases live in
Storage (uploads, Vercel Blob) with their metadata in the database. This module joins the
two: it downloads a case's documents to a writable work folder (Settings.cache_dir, /tmp
in containers), runs it through runs.py and records each step, run id and status in the
database. The api/ routes stay HTTP only.

Statuses in cases.status: new -> running -> awaiting_approval -> saved | rejected |
changes_requested, or finished (the graph ended without the gate) or error. "running" is
also the lock (Database.claim_run); the caller claims before it calls run_events.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from priorauth.schemas import ApprovalDecision, CaseState, ReviewerMessage
from priorauth.service import runs
from priorauth.service.runs import StepEvent

WORK_SUBDIR = "api-cases"


def work_dir(cache_dir: Path) -> Path:
    """Where a case's documents are copied for intake (the only writable place on Vercel)."""
    return Path(cache_dir) / WORK_SUBDIR


def run_status_name(graph, case_id: str) -> str:
    """The database status that matches the case's checkpoint after a run stopped."""
    st = runs.status(graph, case_id)
    if st.status == "awaiting_approval":
        return "awaiting_approval"
    if st.status == "finished":
        if st.decision is ApprovalDecision.APPROVED:
            return "saved"
        if st.decision is not ApprovalDecision.PENDING:
            return st.decision.value
        return "finished"
    return "error"  # stopped part way (not_started / running): a retry continues it


async def run_events(graph, storage, db, case_id: str, work: Path) -> AsyncIterator[StepEvent]:
    """Run (or continue) a stored case until the approval gate or the end, recording each
    step. The caller has claimed the case (db.claim_run). On any failure the status is
    "error"; finished steps stay checkpointed, so a retry continues from them."""
    failed = False
    try:
        case_path = await asyncio.to_thread(storage.download_case_to, case_id, work)
        if runs.has_checkpoint(graph, case_id):
            events = runs.continue_run(graph, case_id)
        else:
            row = db.get_case(case_id) or {}
            db.clear_steps(case_id)
            events = runs.start(graph, case_path, row.get("as_of") or date.today())
        # aclosing: if our consumer goes away, close runs.py's generator now, which waits
        # for the run's thread, so the status below is the one the run really reached.
        async with aclosing(events):
            async for event in events:
                if event.kind == "run_started" and event.run_id:
                    db.add_run(case_id, event.run_id)
                elif event.kind == "step_finished" and event.node:
                    db.add_step(case_id, event.node)
                yield event
    except Exception:
        failed = True
        raise
    finally:
        # Also when the client went away: runs.py finished the run's thread by now.
        db.set_status(case_id, "error" if failed else run_status_name(graph, case_id))


async def decide(
    graph,
    db,
    case_id: str,
    decision: ApprovalDecision,
    reviewer: str,
    note: str | None = None,
) -> CaseState:
    """The reviewer's decision on a case waiting at the gate. Only APPROVED saves (the
    graph's save_packet writes the files and the packet row). ValueError if not waiting."""
    state = await runs.resume_with_decision(graph, case_id, decision, reviewer, note)
    db.set_status(case_id, run_status_name(graph, case_id))
    return state


async def chat(graph, db, case_id: str, question: str, *, client=None) -> ReviewerMessage:
    """Answer a reviewer question about a case waiting at the gate, and record the question
    and the answer in reviewer_chat (checkpoint) and the chat table. The answer changes
    nothing else (agents/reviewer.py). ValueError if the case is not waiting: logging chat
    into a running or finished thread could move the graph. The caller holds the case lock."""
    if runs.status(graph, case_id).status != "awaiting_approval":
        raise ValueError(f"{case_id} is not waiting for approval")
    config = runs.thread_config(case_id)
    answer = await asyncio.to_thread(runs.ask, graph, config, question, client=client)
    asked = runs.current_state(graph, config).reviewer_chat[-2]
    db.add_chat(case_id, asked)
    db.add_chat(case_id, answer)
    return answer


# ---------------------------------------------------------------------------
# Reading cases
# ---------------------------------------------------------------------------


@dataclass
class CaseRecord:
    """Everything the API shows about one case. state is None before its first run."""

    row: dict[str, Any]
    documents: list[dict[str, Any]]
    steps: list[dict[str, Any]]
    state: CaseState | None
    waiting: bool
    packet: dict[str, Any] | None  # the packets row; only after an approved decision
    run_id: str | None  # the latest run's LangSmith id
    current_step: str | None = None
    history: list[str] = field(default_factory=list)


def _state(graph, case_id: str) -> CaseState | None:
    snapshot = graph.get_state(runs.thread_config(case_id))
    return CaseState.model_validate(snapshot.values) if snapshot.values else None


def case_record(graph, db, case_id: str) -> CaseRecord | None:
    row = db.get_case(case_id)
    if row is None:
        return None
    state = _state(graph, case_id)
    st = runs.status(graph, case_id) if state is not None else None
    return CaseRecord(
        row=row,
        documents=db.list_documents(case_id),
        steps=db.list_steps(case_id),
        state=state,
        waiting=st is not None and st.status == "awaiting_approval",
        packet=db.get_packet(case_id),
        run_id=db.latest_run_id(case_id),
        current_step=st.current_step if st else None,
        history=st.steps if st else [],
    )


@dataclass
class CaseSummaryRecord:
    row: dict[str, Any]
    route: str | None
    risk: str | None


def case_summaries(
    graph,
    db,
    *,
    status: str | None = None,
    q: str | None = None,
    offset: int = 0,
    limit: int = 20,
) -> tuple[list[CaseSummaryRecord], int]:
    """One dashboard page: route and risk come from each case's checkpoint (the readiness
    the rules engine decided), so they show as soon as assess_readiness has run."""
    rows, total = db.page_cases(status=status, q=q, offset=offset, limit=limit)
    out = []
    for row in rows:
        state = _state(graph, row["case_id"])
        readiness = state.readiness if state else None
        out.append(
            CaseSummaryRecord(
                row=row,
                route=readiness.route.value if readiness else None,
                risk=readiness.risk.label if readiness and readiness.risk else None,
            )
        )
    return out, total
