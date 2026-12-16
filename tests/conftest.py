from datetime import date
from pathlib import Path

import pytest

from priorauth.intake.oracle import oracle_intake
from priorauth.schemas import DocumentType, Fact

CASE_001 = Path(__file__).resolve().parents[1] / "data" / "cases" / "case_001"
AS_OF = date(2026, 12, 1)


class Case:
    """case_001's documents and facts, with helpers to build variants for tests."""

    def __init__(self):
        self.documents, self.facts = oracle_intake(CASE_001 / "documents")

    def set(self, name: str, value, only_file: str | None = None) -> "Case":
        self.facts = [
            f.model_copy(update={"value": value})
            if f.name == name and (only_file is None or f.source.file == only_file)
            else f
            for f in self.facts
        ]
        return self

    def add(self, name: str, value, file: str = "clinical_note.docx", line: int = 99) -> "Case":
        from priorauth.schemas import SourceRef

        self.facts.append(Fact(name=name, value=value, source=SourceRef(file=file, line=line)))
        return self

    def drop_doc(self, doc_type: DocumentType) -> "Case":
        gone = {d.file for d in self.documents if d.doc_type is doc_type}
        self.documents = [d for d in self.documents if d.file not in gone]
        self.facts = [f for f in self.facts if f.source.file not in gone]
        return self


def _clear_langsmith_env_cache() -> None:
    """langsmith.utils.get_env_var is lru_cached: forget values read before the env above."""
    try:
        from langsmith.utils import get_env_var
    except ImportError:  # langsmith is an optional extra
        return
    get_env_var.cache_clear()


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """No test may reach the Gemini API, even with a key in .env: "auto" means rules.
    Tests that need Gemini behaviour pass a FakeGemini client explicitly."""
    monkeypatch.setenv("PRIORAUTH_OFFLINE", "1")
    # No test sends a trace. LangSmith reads *_TRACING_V2 before *_TRACING (LANGSMITH_ before
    # LANGCHAIN_), so both are set: a stale LANGCHAIN_TRACING_V2=true cannot switch it on.
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGSMITH_TRACING_V2", "false")
    _clear_langsmith_env_cache()
    # build_graph's default checkpointer: each test's runs stay in memory, never in a
    # shared SQLite file or a DATABASE_URL from .env. Tests that need one pass it explicitly.
    monkeypatch.setenv("PRIORAUTH_CHECKPOINTER", "memory")


@pytest.fixture(autouse=True)
def no_committed_policy_index(tmp_path, monkeypatch):
    """Policy search ignores the committed embedding index unless a test points INDEX_PATH at
    one, so tests that count embed calls see the same calls whatever that file holds."""
    try:
        from priorauth.policy import search
    except ImportError:  # optional extras missing
        return
    monkeypatch.setattr(search, "INDEX_PATH", tmp_path / "no_policy_index.json")


@pytest.fixture
def case() -> Case:
    return Case()
