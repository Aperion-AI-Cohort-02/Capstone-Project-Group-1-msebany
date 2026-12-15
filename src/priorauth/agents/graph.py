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
  * The coordinator picks from the fixed NextStep list and is stopped by RunGuards.

The coordinator here is the FIXED RULE-BASED ROUTER (also the baseline in the evaluation
plan). Owner #4 replaces it with the Gemini-driven coordinator, keeping the same graph.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from priorauth import schemas
from priorauth.agents.packet import draft_packet
from priorauth.agents.qa import qa_check
from priorauth.gemini import Usage
from priorauth.intake.tool import intake_documents as real_intake
from priorauth.policy.search import clauses_for_case
from priorauth.rules.engine import assess
from priorauth.schemas import (
    Approval,
    ApprovalDecision,
    CaseDocument,
    CaseState,
    Fact,
    NextStep,
)

IntakeFn = Callable[[str], tuple[list[CaseDocument], list[Fact]]]
DEFAULT_OUTPUT_DIR = Path("runs")

# Checkpoints may only rebuild our own schema classes (an allow-list, not pickle).
_SCHEMA_TYPES = [
    ("priorauth.schemas", name) for name, obj in vars(schemas).items()
    if isinstance(obj, type) and obj.__module__ == "priorauth.schemas"
]


def make_checkpointer() -> InMemorySaver:
    return InMemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=_SCHEMA_TYPES))


def _add_tokens(s: CaseState, usage: Usage) -> schemas.RunGuards:
    return s.guards.model_copy(update={"tokens_used": s.guards.tokens_used + usage.total})


def choose_next_step(s: CaseState) -> tuple[NextStep, str | None]:
    """Rule-based router. Returns the step and, when stopping early, the reason."""
    g = s.guards
    if g.steps_taken >= g.max_steps:
        return NextStep.FINISH, f"step limit of {g.max_steps} reached"
    if not s.documents:
        return NextStep.INTAKE_DOCUMENTS, None
    if not s.policy_clauses:
        return NextStep.SEARCH_POLICY, None
    if s.readiness is None:
        return NextStep.ASSESS_READINESS, None
    if s.packet is None:
        return NextStep.DRAFT_PACKET, None
    if s.packet.qa is None:
        return NextStep.QA_PACKET, None
    if not s.packet.qa.passed:
        if s.packet.qa.attempt < g.max_qa_attempts:
            return NextStep.DRAFT_PACKET, None
        return NextStep.FINISH, f"letter failed QA {g.max_qa_attempts} times"
    if s.approval.decision is ApprovalDecision.PENDING:
        return NextStep.AWAIT_APPROVAL, None
    return NextStep.FINISH, None


def build_graph(intake_fn: IntakeFn = real_intake, output_dir: Path = DEFAULT_OUTPUT_DIR,
                checkpointer=None):
    def coordinator(s: CaseState) -> dict:
        step, reason = choose_next_step(s)
        update = {
            "next_step": step,
            "step_history": [*s.step_history, step],
            "guards": s.guards.model_copy(update={"steps_taken": s.guards.steps_taken + 1}),
        }
        if reason:
            update["errors"] = [*s.errors, reason]
        return update

    def intake_documents(s: CaseState) -> dict:
        documents, facts = intake_fn(s.case_dir)
        return {"documents": documents, "facts": facts}

    def search_policy(s: CaseState) -> dict:
        clauses, usage = clauses_for_case(s)
        return {"policy_clauses": clauses, "guards": _add_tokens(s, usage)}

    def assess_readiness(s: CaseState) -> dict:
        return {"readiness": assess(s.facts, s.documents, s.as_of)}

    def draft(s: CaseState) -> dict:
        # A fresh draft has qa=None, so the coordinator sends it to QA next.
        return {"packet": draft_packet(s)}

    def qa_packet(s: CaseState) -> dict:
        # Attempt number = how many times QA has been chosen so far (the coordinator
        # has already appended this visit to step_history).
        attempt = sum(1 for x in s.step_history if x is NextStep.QA_PACKET)
        report = qa_check(s.packet, s.facts, attempt=attempt, as_of=s.as_of)
        return {"packet": s.packet.model_copy(update={"qa": report})}

    def await_approval(s: CaseState) -> dict:
        answer = interrupt({
            "case_id": s.case_id,
            "route": s.packet.route,
            "letter": s.packet.letter_text,
            "qa_passed": s.packet.qa.passed,
        })
        return {"approval": Approval(
            decision=ApprovalDecision(answer["decision"]),
            reviewer=answer.get("reviewer"),
            note=answer.get("note"),
            decided_at=datetime.now(),
        )}

    def save_packet(s: CaseState) -> dict:
        if s.approval.decision is not ApprovalDecision.APPROVED:  # defence in depth
            raise RuntimeError("refusing to save a packet that is not approved")
        out = output_dir / s.case_id
        out.mkdir(parents=True, exist_ok=True)
        (out / "letter.txt").write_text(s.packet.letter_text, encoding="utf-8")
        (out / "packet.json").write_text(s.packet.model_dump_json(indent=2), encoding="utf-8")
        (out / "readiness.json").write_text(s.readiness.model_dump_json(indent=2), encoding="utf-8")
        (out / "approval.json").write_text(json.dumps(s.approval.model_dump(mode="json"), indent=2),
                                           encoding="utf-8")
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
    workers = [NextStep.INTAKE_DOCUMENTS, NextStep.SEARCH_POLICY, NextStep.ASSESS_READINESS,
               NextStep.DRAFT_PACKET, NextStep.QA_PACKET]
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
