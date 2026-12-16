import json
import statistics
from difflib import SequenceMatcher
from pathlib import Path

import pytest

pytest.importorskip("pytesseract")
pytest.importorskip("cv2")
pytest.importorskip("pypdfium2")

from priorauth.intake import text as text_mod
from priorauth.intake.text import read_document, tesseract_available
from priorauth.schemas import GoldCase

if not tesseract_available():
    pytest.skip("Tesseract is not installed", allow_module_level=True)

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, " ".join(a.split()), " ".join(b.split())).ratio()


def _gold(case_dir: Path) -> GoldCase:
    return GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))


def _sources(case_dir: Path) -> dict:
    return json.loads((case_dir / "sources.json").read_text("utf-8"))


def test_card_ocr_lines_close_to_sources():
    hits = total = 0
    for n in range(1, 11):
        case_dir = CASES / f"case_{n:03d}"
        card = case_dir / "documents" / "insurance_card.png"
        if not card.exists():  # missing-documents cases
            continue
        doc = read_document(card)
        at = {ln.number: ln.text for ln in doc.lines}
        for refs in _sources(case_dir).values():
            for r in refs:
                if r["file"] == "insurance_card.png":
                    total += 1
                    hits += _ratio(at.get(r["line"], ""), r["quote"]) >= 0.8
    assert total and hits / total >= 0.90, f"{hits}/{total}"


def _dev_scans():
    for case_dir in sorted(CASES.glob("case_*")):
        gold = _gold(case_dir)
        if gold.split == "dev":
            for f in gold.details.get("scanned_files", {}):
                yield case_dir, f


def test_scanned_pdf_ocr_close_to_clean():
    line_ratios, hits, total = [], 0, 0
    for case_dir, f in _dev_scans():
        ocr = read_document(case_dir / "documents" / f)
        clean = read_document(case_dir / "clean" / f)
        by_page: dict[int | None, list] = {}
        for ln in ocr.lines:
            by_page.setdefault(ln.page, []).append(ln)

        def best(page, number, text, by_page=by_page):
            near = [ln for ln in by_page.get(page, []) if abs(ln.number - number) <= 2]
            return max((_ratio(ln.text, text) for ln in near), default=0.0)

        line_ratios += [best(ln.page, ln.number, ln.text) for ln in clean.lines]
        for refs in _sources(case_dir).values():
            for r in refs:
                if r["file"] == f:
                    total += 1
                    hits += best(r.get("page"), r["line"], r["quote"]) >= 0.8
    assert total, "no scanned dev files"
    assert statistics.median(line_ratios) >= 0.85
    assert hits / total >= 0.80, f"{hits}/{total}"


def test_ocr_cache_reused(tmp_path, monkeypatch):
    card = CASES / "case_001" / "documents" / "insurance_card.png"
    first = read_document(card, cache_dir=tmp_path)
    assert first.lines

    def boom(*a, **k):
        raise AssertionError("OCR ran again")

    monkeypatch.setattr(text_mod, "ocr_image", boom)
    second = read_document(card, cache_dir=tmp_path)
    assert second.lines == first.lines


def test_scan_flags():
    case_dir, f = next(_dev_scans())
    scan = read_document(case_dir / "documents" / f)
    assert scan.is_scan and not scan.is_image
    assert scan.lines and all(ln.ocr for ln in scan.lines)
    card = read_document(case_dir / "documents" / "insurance_card.png")
    assert card.is_image and not card.is_scan
    assert card.lines and all(ln.ocr and ln.page == 1 for ln in card.lines)


def test_default_ocr_cache_is_under_settings_cache_dir(tmp_path, monkeypatch):
    from priorauth.config import Settings

    monkeypatch.setattr(text_mod, "DEFAULT_CACHE", None)
    monkeypatch.setattr(
        text_mod, "get_settings", lambda: Settings(_env_file=None, cache_dir=tmp_path)
    )
    card = CASES / "case_001" / "documents" / "insurance_card.png"
    first = read_document(card)  # no cache_dir: the default cache
    assert first.lines
    assert len(list((tmp_path / "ocr").glob("*.json"))) == 1

    def boom(*a, **k):
        raise AssertionError("OCR ran again")

    monkeypatch.setattr(text_mod, "ocr_image", boom)
    assert read_document(card).lines == first.lines  # served from the settings cache
    with pytest.raises(AssertionError, match="OCR ran again"):
        read_document(card, cache_dir=None)  # None still means no cache
