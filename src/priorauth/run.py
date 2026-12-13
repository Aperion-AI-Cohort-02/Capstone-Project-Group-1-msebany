"""Run one case end to end from the command line.

    python -m priorauth.run data/cases/case_001 --as-of 2026-12-01

The graph runs until the approval gate, prints the checklist and the letter, then asks
you (the staff reviewer) to approve. Only an approved packet is saved, under runs/.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from langgraph.types import Command

from priorauth.agents.graph import DEFAULT_OUTPUT_DIR, build_graph
from priorauth.schemas import ApprovalDecision, CaseState


def start(graph, case_path: Path, as_of: date) -> tuple[dict, CaseState]:
    """Run until the graph pauses or ends. Returns the LangGraph config and the state."""
    case_id = case_path.name
    config = {"configurable": {"thread_id": case_id}}
    graph.invoke(CaseState(case_id=case_id, case_dir=str(case_path / "documents"), as_of=as_of),
                 config)
    return config, current_state(graph, config)


def resume(graph, config: dict, decision: ApprovalDecision, reviewer: str,
           note: str | None = None) -> CaseState:
    graph.invoke(Command(resume={"decision": decision, "reviewer": reviewer, "note": note}),
                 config)
    return current_state(graph, config)


def current_state(graph, config: dict) -> CaseState:
    return CaseState.model_validate(graph.get_state(config).values)


def is_waiting_for_approval(graph, config: dict) -> bool:
    return bool(graph.get_state(config).interrupts)


def print_summary(s: CaseState) -> None:
    print(f"\nCase {s.case_id}  (prepared as of {s.as_of})")
    print("Steps:", " -> ".join(x.value for x in s.step_history))
    if s.readiness:
        print("\nCriteria:")
        for c in s.readiness.criteria:
            print(f"  {c.criterion}  {c.status.value:<17} {c.rationale}")
            for conflict in c.conflicts:
                print(f"      ! {conflict}")
        print(f"\nRoute: {s.readiness.route.value}")
    if s.packet:
        qa = s.packet.qa
        print(f"QA: {'passed' if qa and qa.passed else 'FAILED'}")
        for issue in (qa.issues if qa else []):
            print(f"  - claim {issue.claim_index}: {issue.problem}")
        print("\n" + "-" * 72 + "\n" + s.packet.letter_text + "-" * 72)
    for e in s.errors:
        print("ERROR:", e)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("case_dir", type=Path)
    ap.add_argument("--as-of", type=date.fromisoformat, default=date.today(),
                    help="date the request is prepared (YYYY-MM-DD); default today")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = ap.parse_args()

    graph = build_graph(output_dir=args.out)
    config, state = start(graph, args.case_dir, args.as_of)
    print_summary(state)
    if not is_waiting_for_approval(graph, config):
        print("\nStopped before the approval step; nothing saved.")
        return

    answer = input("\nApprove this packet? [y = approve / n = reject / c = request changes] ")
    decision = {"y": ApprovalDecision.APPROVED, "c": ApprovalDecision.CHANGES_REQUESTED}.get(
        answer.strip().lower(), ApprovalDecision.REJECTED)
    reviewer = input("Reviewer name: ").strip() or "unknown"
    state = resume(graph, config, decision, reviewer)
    if decision is ApprovalDecision.APPROVED:
        print(f"\nApproved by {reviewer}. Saved to {args.out / state.case_id}/")
    else:
        print(f"\nDecision: {decision.value}. Nothing saved.")


if __name__ == "__main__":
    main()
