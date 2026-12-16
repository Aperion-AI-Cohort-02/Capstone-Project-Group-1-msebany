import json
from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")
pytest.importorskip("docx")
pytest.importorskip("reportlab")

from priorauth.generator.render import Line as RenderLine
from priorauth.generator.render import write_pdf
from priorauth.intake.text import read_document
from priorauth.schemas import GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def _norm(s: str) -> str:
    return " ".join(s.split())


@pytest.mark.parametrize("case_dir", sorted(CASES.glob("case_*")), ids=lambda p: p.name)
def test_text_lines_match_sources(case_dir):
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
    scanned = set(gold.details.get("scanned_files", {}))
    sources = json.loads((case_dir / "sources.json").read_text("utf-8"))
    docs = {}
    for fact, refs in sources.items():
        for r in refs:
            if r["file"] in scanned or r["file"].endswith(".png"):
                continue
            doc = docs.setdefault(r["file"], read_document(case_dir / "documents" / r["file"]))
            at = {(ln.page, ln.number): ln.text for ln in doc.lines}
            got = at.get((r.get("page"), r["line"]))
            assert got is not None, f"{fact}: no line at {r}"
            assert _norm(got) == _norm(r["quote"]), f"{fact} @ {r}"


def test_multipage_pdf_line_numbers(tmp_path):
    lines = [RenderLine(f"Row {i}") for i in range(1, 81)]
    placed = write_pdf(lines, tmp_path / "long.pdf")
    doc = read_document(tmp_path / "long.pdf")
    assert doc.page_count == max(p.page for p in placed) >= 2
    assert [(ln.page, ln.number, ln.text) for ln in doc.lines] == [
        (p.page, p.line, p.text) for p in placed
    ]


def test_docx_has_no_page_and_skips_empty_paragraphs():
    doc = read_document(CASES / "case_001" / "documents" / "clinical_note.docx")
    assert doc.lines
    assert all(ln.page is None for ln in doc.lines)
    assert [ln.number for ln in doc.lines] == list(range(1, len(doc.lines) + 1))
    assert all(ln.text.strip() for ln in doc.lines)
    assert not doc.is_scan and not doc.is_image


def test_text_pdf_is_not_scan():
    doc = read_document(CASES / "case_001" / "documents" / "referral_order.pdf")
    assert doc.lines and not doc.is_scan and not doc.is_image
    assert all(not ln.ocr for ln in doc.lines)
    assert doc.text.splitlines()[0] == doc.lines[0].text


def test_tesseract_cmd_read_from_dotenv(tmp_path, monkeypatch):
    from priorauth.intake.text import _find_tesseract

    fake = tmp_path / "my-tesseract.exe"
    fake.write_text("", encoding="utf-8")
    (tmp_path / ".env").write_text(f"TESSERACT_CMD={fake}\n", encoding="utf-8")
    monkeypatch.setenv("TESSERACT_CMD", "")  # recorded, so pytest restores it afterwards
    monkeypatch.delenv("TESSERACT_CMD")
    monkeypatch.chdir(tmp_path)
    assert _find_tesseract() == str(fake)


def test_dotenv_lookup_does_not_load_other_settings(tmp_path, monkeypatch):
    pytest.importorskip("google.genai")  # agents extra: credentials_available() needs it
    import os

    from priorauth.intake.llm import credentials_available
    from priorauth.intake.text import _find_tesseract

    (tmp_path / ".env").write_text(
        "INTAKE_TEST_OTHER=1\nGEMINI_API_KEY=key-from-dotenv\n", encoding="utf-8"
    )
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "INTAKE_TEST_OTHER"):
        monkeypatch.setenv(var, "")
        monkeypatch.delenv(var)
    monkeypatch.delenv("PRIORAUTH_OFFLINE", raising=False)  # this test checks the real lookup
    monkeypatch.chdir(tmp_path)
    _find_tesseract()
    assert credentials_available() is True
    assert "INTAKE_TEST_OTHER" not in os.environ
    assert "GEMINI_API_KEY" not in os.environ


def _settings_cache(monkeypatch, folder):
    from priorauth.config import Settings
    from priorauth.intake import text as text_mod

    monkeypatch.setattr(text_mod, "DEFAULT_CACHE", None)
    monkeypatch.setattr(
        text_mod, "get_settings", lambda: Settings(_env_file=None, cache_dir=folder)
    )
    return text_mod


def test_ocr_cache_dir_follows_settings(tmp_path, monkeypatch):
    text_mod = _settings_cache(monkeypatch, tmp_path / "cache")
    assert text_mod.ocr_cache_dir() == tmp_path / "cache" / "ocr"


def test_ocr_cache_dir_override_wins(tmp_path, monkeypatch):
    text_mod = _settings_cache(monkeypatch, tmp_path / "cache")
    monkeypatch.setattr(text_mod, "DEFAULT_CACHE", tmp_path / "pinned")
    assert text_mod.ocr_cache_dir() == tmp_path / "pinned"
