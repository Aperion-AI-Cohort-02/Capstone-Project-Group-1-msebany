"""Runs: start, continue and resume a case's graph run, and report where it is.

Why this module: the CLI, the review screen and the coming API all drive the same compiled
graph (agents/graph.py). They differ only in how they show progress, so the orchestration
lives here once and each caller is a thin layer. No business logic: the graph decides every
step; this module only feeds it input and reports what happened.

- start / continue_run are async generators of StepEvent (run_started, one step_finished per
  node, then awaiting_approval or finished), the shape the API streams as Server-Sent Events.
  The graph itself is synchronous and so are its checkpointers (SqliteSaver, the sync
  PostgresSaver), so the run happens in one worker thread and its events reach the event
  loop through a queue.
  A run continues to its pause even if the consumer stops reading: every step is
  checkpointed, so nothing is left half done.
- resume_with_decision is the only way past the approval gate, and only while the run is
  waiting there. save_packet still runs only after "approved" (the graph enforces it).
- One LangGraph thread per case: the thread id is the case id.
- Events carry node names and ids only, never document text or the letter.
"""

from __future__ import annotations

import asyncio
import contextvars
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from langgraph.types import Command
from pydantic import BaseModel

from priorauth.config import get_settings
from priorauth.logs import log_context
from priorauth.schemas import (
    ApprovalDecision,
    CaseState,
    NextStep,
    ReviewerMessage,
    RunGuards,
)
from priorauth.tracing import ROOT_RUN_NAME, run_config

RUN_NAME = ROOT_RUN_NAME  # the LangSmith root run of a run up to the approval gate
DECISION_RUN_NAME = "review_decision"  # the root run that resumes with the reviewer's decision


class StepEvent(BaseModel):
    kind: Literal["run_started", "step_finished", "awaiting_approval", "finished"]
    case_id: str
    node: str | None = None  # set on step_finished
    run_id: str | None = None  # set on run_started; the LangSmith root run id


class RunStatus(BaseModel):
    """Where a case's run is. "running" means it has steps left that are not the approval
    gate: it is running now, or it stopped part way (continue_run picks it up)."""

    status: Literal["not_started", "running", "awaiting_approval", "finished"]
    current_step: str | None  # the next node to run, if any
    steps: list[str]  # the coordinator's choices so far
    decision: ApprovalDecision = ApprovalDecision.PENDING


def thread_config(case_id: str, run_id: UUID | None = None) -> dict[str, Any]:
    """The LangGraph config for a case: its thread, plus the root run's name, metadata and
    tags (priorauth.tracing.run_config) and the masking tracer while tracing is on.
    Pass run_id only for one graph call (it becomes that trace's id)."""
    return {"configurable": {"thread_id": case_id}, **run_config(case_id, run_id=run_id)}


def initial_state(case_path: Path, as_of: date) -> CaseState:
    return CaseState(
        case_id=case_path.name,
        case_dir=str(case_path / "documents"),
        as_of=as_of,
        guards=RunGuards(max_tokens=get_settings().token_budget),
    )


# ---------------------------------------------------------------------------
# Reading a run
# ---------------------------------------------------------------------------


def has_checkpoint(graph, case_id: str) -> bool:
    """True when the case has a saved run (in any state)."""
    return graph.checkpointer.get_tuple({"configurable": {"thread_id": case_id}}) is not None


def current_state(graph, config: dict) -> CaseState:
    return CaseState.model_validate(graph.get_state(config).values)


def is_waiting_for_approval(graph, config: dict) -> bool:
    """True while await_approval is the pending step: paused at its interrupt, or about to
    re-enter it after ask() logged a chat message (update_state clears the interrupt record)."""
    snapshot = graph.get_state(config)
    return bool(snapshot.interrupts) or NextStep.AWAIT_APPROVAL.value in snapshot.next


def status(graph, case_id: str) -> RunStatus:
    config = thread_config(case_id)
    snapshot = graph.get_state(config)
    if not snapshot.values:
        return RunStatus(status="not_started", current_step=None, steps=[])
    state = CaseState.model_validate(snapshot.values)
    if is_waiting_for_approval(graph, config):
        name = "awaiting_approval"
    elif snapshot.next:
        name = "running"
    else:
        name = "finished"
    return RunStatus(
        status=name,
        current_step=snapshot.next[0] if snapshot.next else None,
        steps=[s.value for s in state.step_history],
        decision=state.approval.decision,
    )


# ---------------------------------------------------------------------------
# Driving a run (synchronous core; the CLI and the review service use it directly)
# ---------------------------------------------------------------------------


def iter_steps(graph, graph_input: CaseState | None, case_id: str) -> Iterator[StepEvent]:
    """Run the graph from graph_input (None = from the checkpoint) until it pauses or ends."""
    run_id = uuid4()
    # Log lines from the graph's steps carry the ids (priorauth.logs); the run id is the
    # LangSmith trace id. Set here, in the thread that runs the graph.
    with log_context(case_id=case_id, run_id=run_id, trace_id=run_id):
        yield StepEvent(kind="run_started", case_id=case_id, run_id=str(run_id))
        config = thread_config(case_id, run_id)
        for update in graph.stream(graph_input, config, stream_mode="updates"):
            for node in update:
                if node != "__interrupt__":
                    yield StepEvent(kind="step_finished", case_id=case_id, node=node)
    waiting = is_waiting_for_approval(graph, thread_config(case_id))
    yield StepEvent(kind="awaiting_approval" if waiting else "finished", case_id=case_id)


def prepare(graph, case_path: Path, as_of: date) -> tuple[dict, CaseState]:
    """Run a case from the start until the graph pauses or ends.
    Returns the case's LangGraph config and its state."""
    for _ in iter_steps(graph, initial_state(case_path, as_of), case_path.name):
        pass
    config = thread_config(case_path.name)
    return config, current_state(graph, config)


def resume(
    graph, config: dict, decision: ApprovalDecision, reviewer: str, note: str | None = None
) -> CaseState:
    # Its own trace name, whatever config the caller kept from prepare (CLI, ReviewService).
    graph.invoke(
        Command(resume={"decision": decision, "reviewer": reviewer, "note": note}),
        {**config, "run_name": DECISION_RUN_NAME},
    )
    return current_state(graph, config)


def ask(
    graph, config: dict, question: str, *, reviewer: str = "reviewer", client=None
) -> ReviewerMessage:
    """Answer a reviewer question from the current state and log both in reviewer_chat.

    Only reviewer_chat and the token count change. The update is recorded as the
    coordinator's, so the graph's next step is still await_approval (it re-enters the same
    interrupt) and the approval decision stays with the reviewer.
    """
    from priorauth.agents.reviewer import answer_question

    s = current_state(graph, config)
    answer, usage = answer_question(s, question, client=client)
    asked = ReviewerMessage(role="reviewer", content=question.strip())
    graph.update_state(
        config,
        {
            "reviewer_chat": [*s.reviewer_chat, asked, answer],
            "guards": s.guards.model_copy(
                update={"tokens_used": s.guards.tokens_used + usage.total}
            ),
        },
        as_node="coordinator",
    )
    return answer


# ---------------------------------------------------------------------------
# Async API (for the HTTP layer)
# ---------------------------------------------------------------------------


@dataclass
class _Failed:
    error: BaseException


_DONE = object()


async def _in_thread(events: Iterator[StepEvent]) -> AsyncIterator[StepEvent]:
    """Drain a synchronous event iterator in one worker thread and yield its events here.
    The worker's exception, if any, is raised to the consumer. The context (e.g. the
    LangSmith parent run) is copied into the thread."""
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Any] = asyncio.Queue()

    def work() -> None:
        try:
            for event in events:
                loop.call_soon_threadsafe(queue.put_nowait, event)
        except BaseException as e:  # noqa: BLE001  handed to the consumer, which raises it
            loop.call_soon_threadsafe(queue.put_nowait, _Failed(e))
        finally:
            loop.call_soon_threadsafe(queue.put_nowait, _DONE)

    worker = loop.run_in_executor(None, contextvars.copy_context().run, work)
    try:
        while (item := await queue.get()) is not _DONE:
            if isinstance(item, _Failed):
                raise item.error
            yield item
    finally:
        await worker  # never leave the run racing on after the consumer is gone


async def start(graph, case_path: Path, as_of: date) -> AsyncIterator[StepEvent]:
    """Run a case from the start (a new run in the case's thread) until it pauses or ends.
    To start over, the caller deletes the thread's checkpoints first."""
    # aclosing: closing this generator closes _in_thread now, which waits for the worker.
    async with aclosing(
        _in_thread(iter_steps(graph, initial_state(case_path, as_of), case_path.name))
    ) as events:
        async for event in events:
            yield event


async def continue_run(graph, case_id: str) -> AsyncIterator[StepEvent]:
    """Continue a saved run from its last checkpoint (e.g. after a restart mid-run).
    At the approval gate it only reports awaiting_approval: a person must decide."""
    if not has_checkpoint(graph, case_id):
        raise ValueError(f"{case_id} has no saved run to continue")
    if is_waiting_for_approval(graph, thread_config(case_id)):
        yield StepEvent(kind="awaiting_approval", case_id=case_id)
        return
    async with aclosing(_in_thread(iter_steps(graph, None, case_id))) as events:
        async for event in events:
            yield event


async def resume_with_decision(
    graph,
    case_id: str,
    decision: ApprovalDecision,
    reviewer: str,
    note: str | None = None,
) -> CaseState:
    """Give the reviewer's decision to a run waiting at the approval gate. Only APPROVED
    leads to save_packet."""
    if decision is ApprovalDecision.PENDING:
        raise ValueError("a decision is required")
    if not is_waiting_for_approval(graph, thread_config(case_id)):
        raise ValueError(f"{case_id} is not waiting for approval")
    run_id = uuid4()
    with log_context(case_id=case_id, run_id=run_id, trace_id=run_id):
        return await asyncio.to_thread(
            resume, graph, thread_config(case_id, run_id), decision, reviewer, note
        )
