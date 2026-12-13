from pathlib import Path

import pytest

pytest.importorskip("augraphy")
pypdfium2 = pytest.importorskip("pypdfium2")
pdfplumber = pytest.importorskip("pdfplumber")

import numpy as np
from helpers import assert_sources_match
from test_render import GOLD_001, render_variant

from priorauth.generator.render import Line, write_pdf
from priorauth.generator.scan import degrade_pdf


def _two_page_pdf(path: Path) -> Path:
    write_pdf([Line(f"Line number {i} of a long document.") for i in range(60)], path)
    return path


def _page_pixels(path: Path) -> np.ndarray:
    pdf = pypdfium2.PdfDocument(str(path))
    return np.asarray(pdf[0].render(scale=1).to_pil().convert("L"))


def test_degraded_pdf_has_no_text_and_same_pages(tmp_path):
    clean = _two_page_pdf(tmp_path / "clean.pdf")
    assert degrade_pdf(clean, tmp_path / "scan.pdf", "scan", seed=7) == 2
    with pdfplumber.open(tmp_path / "scan.pdf") as pdf:
        assert len(pdf.pages) == 2
        assert all(not (p.extract_text() or "").strip() for p in pdf.pages)


def test_degrade_is_deterministic(tmp_path):
    import time

    clean = _two_page_pdf(tmp_path / "clean.pdf")
    degrade_pdf(clean, tmp_path / "a.pdf", "fax", seed=3)
    time.sleep(1.1)  # PDF timestamps have one-second resolution
    degrade_pdf(clean, tmp_path / "b.pdf", "fax", seed=3)
    assert np.array_equal(_page_pixels(tmp_path / "a.pdf"), _page_pixels(tmp_path / "b.pdf"))
    # Byte-identical too (no timestamps), so rebuilding does not churn git.
    assert (tmp_path / "a.pdf").read_bytes() == (tmp_path / "b.pdf").read_bytes()


def test_render_case_scanned_note(tmp_path):
    docs = {("clinical_note.pdf" if k == "clinical_note.docx" else k): v
            for k, v in GOLD_001.document_types.items()}
    scanned = {"clinical_note.pdf": "fax", "therapy_record.pdf": "scan"}
    case_dir, sources = render_variant(tmp_path, details={"scanned_files": scanned},
                                       document_types=docs)
    with pdfplumber.open(case_dir / "documents" / "clinical_note.pdf") as pdf:
        assert not "".join(p.extract_text() or "" for p in pdf.pages).strip()
    assert (case_dir / "clean" / "clinical_note.pdf").exists()
    note_refs = [r for refs in sources.values() for r in refs if r.file == "clinical_note.pdf"]
    assert note_refs and all(r.page is not None for r in note_refs)
    assert_sources_match(sources, case_dir / "documents", case_dir / "clean",
                         frozenset(scanned))


def test_scanned_file_must_be_pdf(tmp_path):
    with pytest.raises(ValueError, match="insurance_card.png"):
        render_variant(tmp_path, details={"scanned_files": {"insurance_card.png": "scan"}})


def test_degrade_accepts_any_crc32_seed(tmp_path):
    clean = _two_page_pdf(tmp_path / "clean.pdf")
    assert degrade_pdf(clean, tmp_path / "out.pdf", "scan", seed=2**32 - 1) == 2
