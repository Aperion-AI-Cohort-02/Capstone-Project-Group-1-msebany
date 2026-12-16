"""The review service: the only thing a user interface calls.

The Streamlit screen (ui/app.py) uses it today; a FastAPI wrapper for another frontend
would call the same methods. It holds one compiled graph whose checkpoints are in Postgres
(DATABASE_URL) or a SQLite file (agents.graph.make_checkpointer), so a run paused for
approval survives a restart of the screen.

One run per case: preparing a case again replaces its previous run (the LangGraph thread
id is the case id). Only an approved decision writes anything, through the Storage given
(default: LocalStorage under output_dir).

The graph orchestration itself (start, resume, ask, status) is in service/runs.py, shared
with the CLI and the API. A given checkpoint_path always means that SQLite file.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal

from priorauth.agents.graph import (
    DEFAULT_OUTPUT_DIR,
    IntakeFn,
    build_graph,
    make_checkpointer,
    make_sqlite_checkpointer,
)
from priorauth.gemini import available
from priorauth.schemas import ApprovalDecision, CaseState, ReviewerMessage
from priorauth.service.runs import (
    ask,
    current_state,
    is_waiting_for_approval,
    prepare,
    resume,
    thread_config,
)
from priorauth.storage import LocalStorage, Storage
from priorauth.storage.base import packet_prefix

DEFAULT_CASES_DIR = Path("data/cases")


@dataclass(frozen=True)
class CaseInfo:
    """What the case picker shows: the ID and preparation date, never gold answers."""

    case_id: str
    as_of: date


@dataclass(frozen=True)
class CaseView:
    state: CaseState
    waiting: bool  # paused at the approval gate
    saved_to: Path | None  # set only after an approved decision (a blob prefix for Blob)


def list_cases(cases_dir: Path = DEFAULT_CASES_DIR) -> list[CaseInfo]:
    out = []
    for d in sorted(p for p in cases_dir.iterdir() if (p / "documents").is_dir()):
        gold = d / "gold.json"
        as_of = (
            date.fromisoformat(json.loads(gold.read_text(encoding="utf-8"))["as_of"])
            if gold.exists()
            else date.today()
        )
        out.append(CaseInfo(case_id=d.name, as_of=as_of))
    return out


class ReviewService:
    def __init__(
        self,
        cases_dir: Path = DEFAULT_CASES_DIR,
        checkpoint_path: Path | None = None,
        output_dir: Path = DEFAULT_OUTPUT_DIR,
        *,
        intake_fn: IntakeFn | None = None,
        use_gemini: bool | Literal["auto"] = "auto",
        client=None,
        storage: Storage | None = None,
        db=None,
    ):
        self.cases_dir = cases_dir
        self.output_dir = output_dir
        self.storage = storage if storage is not None else LocalStorage(runs_dir=output_dir)
        self.client = client
        # What build_graph decides for "auto"; read-only, for the screen to show.
        self.gemini_enabled = (
            (client is not None or available()) if use_gemini == "auto" else bool(use_gemini)
        )
        # Built once per service (setup() runs here): Postgres or SQLite by Settings.
        self.checkpointer = (
            make_sqlite_checkpointer(checkpoint_path)
            if checkpoint_path is not None
            else make_checkpointer()
        )
        self.graph = build_graph(
            intake_fn=intake_fn,
            output_dir=output_dir,
            checkpointer=self.checkpointer,
            use_gemini=use_gemini,
            client=client,
            storage=self.storage,
            db=db,
        )
        self._cases = {c.case_id: c for c in list_cases(cases_dir)}

    @property
    def cases(self) -> list[CaseInfo]:
        return list(self._cases.values())

    def _info(self, case_id: str) -> CaseInfo:
        if case_id not in self._cases:  # also stops paths like "../x" reaching the graph
            raise ValueError(f"unknown case {case_id!r}")
        return self._cases[case_id]

    @staticmethod
    def _config(case_id: str) -> dict:
        return thread_config(case_id)

    def _view(self, case_id: str) -> CaseView:
        config = self._config(case_id)
        state = current_state(self.graph, config)
        approved = state.approval.decision is ApprovalDecision.APPROVED
        return CaseView(
            state=state,
            waiting=is_waiting_for_approval(self.graph, config),
            saved_to=self._saved_to(case_id) if approved else None,
        )

    def _saved_to(self, case_id: str) -> Path | None:
        if isinstance(self.storage, LocalStorage):
            folder = self.storage.packet_dir(case_id)
            return folder if folder.exists() else None
        found = self.storage.get_packet_file(case_id, "approval.json") is not None
        return Path(packet_prefix(case_id)) if found else None

    def prepare(self, case_id: str, as_of: date | None = None) -> CaseView:
        """Run the case from the start until the approval gate (or an early finish)."""
        info = self._info(case_id)
        self.checkpointer.delete_thread(case_id)
        prepare(self.graph, self.cases_dir / case_id, as_of or info.as_of)
        return self._view(case_id)

    def load(self, case_id: str) -> CaseView | None:
        """The case's current run, or None if it has not been prepared."""
        self._info(case_id)
        if self.graph.get_state(self._config(case_id)).values == {}:
            return None
        return self._view(case_id)

    def ask(self, case_id: str, question: str) -> ReviewerMessage:
        self._info(case_id)
        if not question.strip():
            raise ValueError("empty question")
        return ask(self.graph, self._config(case_id), question, client=self.client)

    def decide(
        self, case_id: str, decision: ApprovalDecision, reviewer: str, note: str | None = None
    ) -> CaseView:
        """The reviewer's decision. Only APPROVED saves the packet."""
        self._info(case_id)
        if not reviewer.strip():
            raise ValueError("a reviewer name is required")
        if decision is ApprovalDecision.PENDING:
            raise ValueError("a decision is required")
        config = self._config(case_id)
        if not is_waiting_for_approval(self.graph, config):
            raise ValueError(f"{case_id} is not waiting for approval")
        resume(self.graph, config, decision, reviewer.strip(), (note or "").strip() or None)
        return self._view(case_id)
