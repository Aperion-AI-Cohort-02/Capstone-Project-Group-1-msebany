"""The Case Coordinator's choice of next step: the rule router and the Gemini coordinator.

- rule_next_step is the fixed router (the baseline and the no-key fallback).
- gemini_next_step asks Gemini to pick from valid_steps(s) only. Run limits (steps, tokens,
  time) are checked first, so a run past its limits never asks Gemini again. Any answer that
  is missing, invalid JSON or not a valid step is replaced by the rule choice, and the reason
  is recorded as "coordinator fallback: ...".

Gemini chooses only the order of work. It never decides a criterion status, the route or
approval, and save_packet is not a coordinator step at all (only await_approval leads to it).
Gemini sees a summary of the run's progress, never document text.
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from priorauth.gemini import Usage, generate_json
from priorauth.schemas import ApprovalDecision, CaseState, NextStep


class StepChoice(BaseModel):
    next_step: str
    reason: str


SYSTEM = (
    "You are the Case Coordinator of a prior-authorization workflow that prepares a packet "
    "for a lumbar spine MRI (CPT 72148) under payer policy CRHP-RAD-014. Choose the next "
    "step of the workflow from the list `valid_steps` you are given, and give a one-sentence "
    "reason. Answer `next_step` with one of `valid_steps` exactly as written. You do not "
    "decide whether a criterion is met, the route or approval: deterministic tools and a "
    "human reviewer do that. Choose `finish` only when continuing cannot help."
)


def limit_reached(s: CaseState, elapsed_seconds: float = 0.0) -> str | None:
    """Why the run must stop now (step, token or time limit), or None."""
    g = s.guards
    if g.steps_taken >= g.max_steps:
        return f"step limit of {g.max_steps} reached"
    if g.tokens_used >= g.max_tokens:
        return f"token limit of {g.max_tokens} reached"
    if elapsed_seconds >= g.max_seconds:
        return f"time limit of {g.max_seconds} s reached"
    return None


def _stage_step(s: CaseState) -> tuple[NextStep, str | None]:
    """The next step by stage, ignoring run limits."""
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
        if s.packet.qa.attempt < s.guards.max_qa_attempts:
            return NextStep.DRAFT_PACKET, None
        return NextStep.FINISH, f"letter failed QA {s.guards.max_qa_attempts} times"
    if s.approval.decision is ApprovalDecision.PENDING:
        return NextStep.AWAIT_APPROVAL, None
    return NextStep.FINISH, None


def rule_next_step(s: CaseState, elapsed_seconds: float = 0.0) -> tuple[NextStep, str | None]:
    """Rule-based router. Returns the step and, when stopping early, the reason."""
    reason = limit_reached(s, elapsed_seconds)
    if reason:
        return NextStep.FINISH, reason
    return _stage_step(s)


def valid_steps(s: CaseState) -> list[NextStep]:
    """Steps the coordinator may take now: the next unfinished step, or finish.

    The workflow is a chain (each step needs the previous step's output), so the only real
    choice is to continue or stop. Earlier steps are not offered again, because re-running
    one would leave the later results (readiness, letter, QA) stale.
    """
    step, _ = _stage_step(s)
    return [step] if step is NextStep.FINISH else [step, NextStep.FINISH]


def _summary(s: CaseState, valid: list[NextStep]) -> str:
    """The run's progress for the prompt: counts and flags only, never document text."""
    qa = s.packet.qa if s.packet else None
    return json.dumps(
        {
            "case_id": s.case_id,
            "documents_read": len(s.documents),
            "facts_extracted": len(s.facts),
            "policy_clauses_found": len(s.policy_clauses),
            "readiness_assessed": s.readiness is not None,
            "letter_drafted": s.packet is not None,
            "qa": None
            if qa is None
            else {
                "passed": qa.passed,
                "attempt": qa.attempt,
                "issues": len(qa.issues),
                "max_attempts": s.guards.max_qa_attempts,
            },
            "approval": s.approval.decision.value,
            "steps_so_far": [x.value for x in s.step_history],
            "steps_taken": s.guards.steps_taken,
            "max_steps": s.guards.max_steps,
            "valid_steps": [x.value for x in valid],
        },
        indent=1,
    )


def gemini_next_step(
    s: CaseState, *, client=None, elapsed_seconds: float = 0.0
) -> tuple[NextStep, str | None, Usage]:
    """Gemini's choice among valid_steps(s); the rule choice whenever that fails."""
    reason = limit_reached(s, elapsed_seconds)
    if reason:
        return NextStep.FINISH, reason, Usage()
    rule_step, rule_reason = _stage_step(s)
    valid = valid_steps(s)
    if len(valid) == 1:  # nothing to choose
        return rule_step, rule_reason, Usage()

    # trace_answer: a step name and a one-sentence reason, readable in LangSmith for
    # debugging routing (the only Gemini answer shown in traces; see gemini.py).
    answer, usage = generate_json(
        _summary(s, valid), StepChoice, SYSTEM, client=client, trace_answer=True
    )
    if answer is None:
        return rule_step, "coordinator fallback: no valid answer from Gemini", usage
    if answer.next_step not in {x.value for x in valid}:
        return (
            rule_step,
            f"coordinator fallback: {answer.next_step!r} is not a valid step now",
            usage,
        )
    step = NextStep(answer.next_step)
    if step is NextStep.FINISH and rule_step is not NextStep.FINISH:
        return step, f"coordinator finished early: {answer.reason}", usage
    return step, rule_reason if step is rule_step else None, usage
