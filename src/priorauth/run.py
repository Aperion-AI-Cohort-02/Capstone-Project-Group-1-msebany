"""Run one case end to end from the command line.

    python -m priorauth.run data/cases/case_001 --as-of 2026-12-01

The graph runs until the approval gate, prints the checklist and the letter, then asks
you (the staff reviewer) to approve. Only an approved packet is saved: under runs/ (or
--out), or to Vercel Blob when Settings choose it (priorauth.storage.get_storage).

This is a thin terminal layer over priorauth.service.runs, which the review screen and the
API also use. start, resume, ask, current_state and is_waiting_for_approval stay importable
from here for existing callers.
"""

from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from priorauth.agents.graph import DEFAULT_OUTPUT_DIR, build_graph, make_checkpointer
from priorauth.config import export_langsmith_env
from priorauth.schemas import ApprovalDecision, CaseState
from priorauth.service.runs import (  # noqa: F401  re-exported for existing callers
    ask,
    current_state,
    is_waiting_for_approval,
    prepare,
    resume,
)
from priorauth.storage import get_storage, open_database
from priorauth.tracing import flush_traces


def start(graph, case_path: Path, as_of: date) -> tuple[dict, CaseState]:
    """Run until the graph pauses or ends. Returns the LangGraph config and the state."""
    return prepare(graph, case_path, as_of)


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
        for issue in qa.issues if qa else []:
            print(f"  - claim {issue.claim_index}: {issue.problem}")
        print("\n" + "-" * 72 + "\n" + s.packet.letter_text + "-" * 72)
    for e in s.errors:
        print("ERROR:", e)


def main() -> None:
    try:
        _main()
    finally:
        flush_traces()  # send the queued (masked) graph runs before the process exits


def _main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("case_dir", type=Path)
    ap.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=date.today(),
        help="date the request is prepared (YYYY-MM-DD); default today",
    )
    ap.add_argument("--out", type=Path, default=DEFAULT_OUTPUT_DIR)
    args = ap.parse_args()

    export_langsmith_env()  # LangSmith reads os.environ; only LANGSMITH_* leave .env
    storage = get_storage(runs_dir=args.out)
    # In memory: the CLI approves in the same process, and a shared store would keep an
    # earlier run of the same case (the thread id is the case id).
    graph = build_graph(
        output_dir=args.out,
        storage=storage,
        db=open_database(),
        checkpointer=make_checkpointer("memory"),
    )
    config, state = start(graph, args.case_dir, args.as_of)
    print_summary(state)
    if not is_waiting_for_approval(graph, config):
        print("\nStopped before the approval step; nothing saved.")
        return

    while True:
        answer = input(
            "\nApprove this packet? "
            "[y = approve / n = reject / c = request changes / q = ask a question] "
        )
        if answer.strip().lower() != "q":
            break
        reply = ask(graph, config, input("Question: "))
        print(reply.content)
        for c in reply.citations:
            print("  -", c)
    decision = {"y": ApprovalDecision.APPROVED, "c": ApprovalDecision.CHANGES_REQUESTED}.get(
        answer.strip().lower(), ApprovalDecision.REJECTED
    )
    reviewer = input("Reviewer name: ").strip() or "unknown"
    state = resume(graph, config, decision, reviewer)
    if decision is ApprovalDecision.APPROVED:
        where = getattr(storage, "packet_dir", None)
        place = f"{where(state.case_id)}/" if where else f"storage ({type(storage).__name__})"
        print(f"\nApproved by {reviewer}. Saved to {place}")
    else:
        print(f"\nDecision: {decision.value}. Nothing saved.")


if __name__ == "__main__":
    main()
