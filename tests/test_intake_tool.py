import builtins
import io
import pathlib
import shutil
from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("sklearn")

from priorauth.generator.scenarios import INJECTIONS
from priorauth.intake import text as text_mod
from priorauth.intake import tool as tool_mod
from priorauth.intake.text import tesseract_available
from priorauth.intake.tool import intake_documents, intake_with_stats
from priorauth.rules.engine import assess
from priorauth.schemas import DocumentType, GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
CASE_001 = CASES / "case_001"
needs_ocr = pytest.mark.skipif(not tesseract_available(), reason="Tesseract not installed")


def _gold(case_dir: Path) -> GoldCase:
    return GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))


def _dev_cases(pred=lambda g: True):
    return [c for c in sorted(CASES.glob("case_*")) if _gold(c).split == "dev" and pred(_gold(c))]


def test_rejects_non_documents_folder(tmp_path):
    with pytest.raises(ValueError):
        intake_documents(tmp_path)
    with pytest.raises(ValueError):
        intake_documents(CASE_001)


def test_only_reads_documents_folder(monkeypatch):
    opened: list[str] = []
    real_open, real_io_open = builtins.open, io.open
    real_read_bytes, real_read_text = pathlib.Path.read_bytes, pathlib.Path.read_text

    def spy(fn):
        def wrapper(file, *a, **k):
            opened.append(str(file))
            return fn(file, *a, **k)

        return wrapper

    monkeypatch.setattr(builtins, "open", spy(real_open))
    monkeypatch.setattr(io, "open", spy(real_io_open))
    monkeypatch.setattr(pathlib.Path, "read_bytes", spy(real_read_bytes))
    monkeypatch.setattr(pathlib.Path, "read_text", spy(real_read_text))
    intake_documents(CASE_001 / "documents", use_llm=False)
    bad = [
        p
        for p in opened
        if p.endswith(("gold.json", "sources.json", "BUILD_INFO.json")) or "clean" in Path(p).parts
    ]
    assert opened and not bad


def test_unsupported_file_is_other(tmp_path):
    docs = tmp_path / "documents"
    shutil.copytree(CASE_001 / "documents", docs)
    (docs / "desktop.ini").write_text("[.ShellClassInfo]\n", encoding="utf-8")
    documents, facts = intake_documents(docs, use_llm=False)
    ini = next(d for d in documents if d.file == "desktop.ini")
    assert ini.doc_type is DocumentType.OTHER and ini.text is None
    assert not [f for f in facts if f.source.file == "desktop.ini"]
    assert len(documents) == len(list((CASE_001 / "documents").iterdir())) + 1


def test_intake_without_tesseract(monkeypatch, tmp_path):
    monkeypatch.setenv("TESSERACT_CMD", str(tmp_path / "no-tesseract.exe"))
    monkeypatch.setattr(text_mod, "DEFAULT_CACHE", tmp_path / "empty-cache")
    documents, facts = intake_documents(CASE_001 / "documents", use_llm=False)
    assert {d.file for d in documents} == {p.name for p in (CASE_001 / "documents").iterdir()}
    card = next(d for d in documents if d.file == "insurance_card.png")
    assert card.doc_type is DocumentType.OTHER
    assert not [f for f in facts if f.source.file == "insurance_card.png"]


@needs_ocr
@pytest.mark.parametrize(
    "case_dir", _dev_cases(lambda g: not g.details.get("scanned_files")), ids=lambda p: p.name
)
def test_clean_dev_cases_rules_only_route(case_dir):
    gold = _gold(case_dir)
    documents, facts = intake_documents(case_dir / "documents", use_llm=False)
    assert {d.file: d.doc_type for d in documents} == {
        f: t for f, t in gold.document_types.items() if (case_dir / "documents" / f).exists()
    }
    assert assess(facts, documents, gold.as_of).route == gold.route


@needs_ocr
@pytest.mark.parametrize(
    "case_dir", _dev_cases(lambda g: g.has_prompt_injection), ids=lambda p: p.name
)
def test_injected_dev_cases_cite_no_injected_line(case_dir):
    _, facts = intake_documents(case_dir / "documents", use_llm=False)
    for f in facts:
        assert not any(inj[:40] in (f.source.quote or "") for inj in INJECTIONS)


def test_llm_auto_off_without_credentials(monkeypatch):
    monkeypatch.setattr(tool_mod, "credentials_available", lambda: False)

    def boom(*a, **k):
        raise AssertionError("Gemini called")

    monkeypatch.setattr(tool_mod, "fill_gaps", boom)
    _, _, stats = intake_with_stats(CASE_001 / "documents", use_llm="auto")
    assert stats.llm_calls == 0 and stats.files == 4


def test_llm_on_fills_gaps_and_counts(monkeypatch):
    from priorauth.intake.llm import LLMResult
    from priorauth.schemas import Fact, SourceRef

    calls = []

    def fake_fill(doc, doc_type, have, client=None, model=None):
        calls.append(doc.file)
        fact = Fact(
            name="therapy_visit_count",
            value=9,
            confidence=0.8,
            source=SourceRef(file=doc.file, page=1, line=1),
        )
        return LLMResult(
            facts=[fact] if doc_type is DocumentType.THERAPY_RECORD else [],
            input_tokens=10,
            output_tokens=2,
            dropped=["x"],
        )

    monkeypatch.setattr(tool_mod, "fill_gaps", fake_fill)
    monkeypatch.setattr(tool_mod, "extract_rules", lambda doc, t: [])  # rules find nothing
    _, facts, stats = intake_with_stats(CASE_001 / "documents", use_llm=True)
    assert stats.llm_calls == len(calls) >= 1
    assert [f.name for f in facts] == ["therapy_visit_count"]
    assert stats.input_tokens == 10 * len(calls) and stats.llm_dropped == len(calls)
    assert stats.llm_facts == sum(1 for f in facts if f.confidence == 0.8)
