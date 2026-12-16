"""NPI retry: a scanned NPI line that fails the check digit is re-read once without blur."""

from pathlib import Path

import pytest

from priorauth.intake import text as text_mod
from priorauth.intake.normalize import parse_npi
from priorauth.intake.text import DocText, Line
from priorauth.intake.tool import retry_npi_lines

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
VALID = "2122838016"  # passes the NPI check digit
MISREAD = "2122838046"  # case_002's OCR reading: one digit off, fails the check digit
ANOTHER_INVALID = "9201618639"
PATH = Path("referral_order.pdf")


def _doc(*texts: str, ocr: bool = True, page: int | None = 1) -> DocText:
    lines = [Line(page, i, t, ocr=ocr) for i, t in enumerate(texts, 1)]
    return DocText(PATH.name, lines, is_scan=ocr, is_image=False, page_count=1)


@pytest.fixture
def reread(monkeypatch):
    """Fake ocr_page: returns the lines set in .lines and records each call."""

    class Fake:
        lines: list[str] = []
        calls: list[tuple] = []

    def fake(path, page, *, blur=True, cache_dir=None):
        Fake.calls.append((Path(path).name, page, blur))
        return list(Fake.lines)

    monkeypatch.setattr(text_mod, "ocr_page", fake)
    return Fake


def test_numbers_used_here_are_what_they_claim():
    assert parse_npi(VALID) == VALID
    assert parse_npi(MISREAD) is None
    assert parse_npi(ANOTHER_INVALID) is None


def test_misread_npi_line_is_replaced_by_a_valid_reread(reread):
    order_line = "Ordering provider: Heather Hughes, MD NPI: {}"
    doc = _doc("Patient: Anthony Alexander", order_line.format(MISREAD))
    reread.lines = ["Patient: Anthony Alexander", order_line.format(VALID)]
    out, retried, fixed = retry_npi_lines(doc, PATH)
    assert (retried, fixed) == (1, 1)
    assert reread.calls == [(PATH.name, 1, False)]  # one re-read, without blur
    new = out.lines[1]
    assert parse_npi(new.text) == VALID
    assert (new.page, new.number, new.ocr) == (1, 2, True)  # citation does not move
    assert out.lines[0] == doc.lines[0]


def test_read_numbered_applies_the_retry_intake_applies(reread, monkeypatch):
    """The evidence viewer's reader (read_numbered) shows the lines intake cited."""
    from priorauth.intake.tool import read_numbered

    order_line = "Ordering provider: Heather Hughes, MD NPI: {}"
    doc = _doc("Patient: Anthony Alexander", order_line.format(MISREAD))
    monkeypatch.setattr(text_mod, "read_document", lambda path: doc)
    reread.lines = [order_line.format(VALID)]
    out, retried, fixed = read_numbered(PATH)
    assert (retried, fixed) == (1, 1)
    assert [ln.text for ln in out.lines] == ["Patient: Anthony Alexander", order_line.format(VALID)]


def test_reread_with_an_invalid_npi_is_never_accepted(reread):
    doc = _doc(f"Ordering provider: Mary Williams, MD NPI: {MISREAD}")
    reread.lines = [f"Ordering provider: Mary Williams, MD NPI: {ANOTHER_INVALID}"]
    out, retried, fixed = retry_npi_lines(doc, PATH)
    assert (retried, fixed) == (1, 0)
    assert out.lines == doc.lines


def test_valid_npi_on_a_different_line_is_not_borrowed(reread):
    doc = _doc(f"Ordering provider: Heather Hughes, MD NPI: {MISREAD}")
    reread.lines = [f"Billing office contact, see attached NPI registry printout {VALID} x"]
    out, _, fixed = retry_npi_lines(doc, PATH)
    assert fixed == 0
    assert out.lines == doc.lines


def test_unreadable_npi_line_stays_as_it_was(reread):
    doc = _doc("7 # provider: By Reeves, DO NPI: hak +")
    reread.lines = ["7 # provider: Reeves, DO NPI: 394434 4 #"]
    out, retried, fixed = retry_npi_lines(doc, PATH)
    assert (retried, fixed) == (1, 0)
    assert out.lines == doc.lines


def test_no_retry_when_the_npi_already_passes(reread):
    doc = _doc(f"Ordering provider: Heather Hughes, MD NPI: {VALID}")
    out, retried, fixed = retry_npi_lines(doc, PATH)
    assert (retried, fixed) == (0, 0)
    assert reread.calls == []
    assert out is doc


def test_no_retry_on_text_layer_lines(reread):
    """Only OCR lines are re-read: a text PDF or DOCX says what it says."""
    doc = _doc(f"Ordering provider: Heather Hughes, MD NPI: {MISREAD}", ocr=False, page=None)
    out, retried, _ = retry_npi_lines(doc, PATH)
    assert retried == 0
    assert reread.calls == []
    assert out is doc


def test_each_page_is_reread_once(reread):
    lines = [
        Line(1, 1, f"Ordering provider NPI: {MISREAD}", ocr=True),
        Line(1, 2, f"Referring provider NPI: {MISREAD}", ocr=True),
        Line(2, 1, f"Supervising provider NPI: {MISREAD}", ocr=True),
    ]
    doc = DocText(PATH.name, lines, is_scan=True, is_image=False, page_count=2)
    reread.lines = []
    _, retried, fixed = retry_npi_lines(doc, PATH)
    assert (retried, fixed) == (3, 0)
    assert [c[1] for c in reread.calls] == [1, 2]


def test_ocr_page_caches_apart_from_read_document(tmp_path, monkeypatch):
    """ocr_page's cache key carries the page and settings, so it never returns (or
    overwrites) read_document's cached result for the same file."""
    pytest.importorskip("PIL")
    from PIL import Image

    img = tmp_path / "card.png"
    Image.new("RGB", (40, 20), "white").save(img)
    seen = []

    def fake_ocr(image, blur=True):
        seen.append(blur)
        return ["line read with blur" if blur else "line read without blur"]

    monkeypatch.setattr(text_mod, "ocr_image", fake_ocr)
    cache = tmp_path / "cache"
    assert text_mod.read_document(img, cache_dir=cache).lines[0].text == "line read with blur"
    assert text_mod.ocr_page(img, 1, blur=False, cache_dir=cache) == ["line read without blur"]
    assert text_mod.ocr_page(img, 1, blur=False, cache_dir=cache) == ["line read without blur"]
    assert seen == [True, False]  # the second ocr_page call came from the cache
    assert len(list(cache.iterdir())) == 2


# ---------------------------------------------------------------------------
# Real OCR (needs Tesseract, like tests/test_intake_ocr.py)
# ---------------------------------------------------------------------------


def _needs_tesseract():
    for mod in ("pytesseract", "cv2", "pypdfium2", "pdfplumber"):
        pytest.importorskip(mod)
    if not text_mod.tesseract_available():
        pytest.skip("Tesseract not installed")


def _npi_facts(case: str):
    from priorauth.intake.tool import intake_with_stats

    _, facts, stats = intake_with_stats(CASES / case / "documents", use_llm=False)
    return [f for f in facts if f.name == "ordering_provider_npi"], stats


def test_case_002_npi_is_recovered_with_its_citation():
    """The blur merges a speck into a "1" on case_002's scanned order; the re-read fixes it."""
    _needs_tesseract()
    facts, stats = _npi_facts("case_002")
    assert [f.value for f in facts] == [VALID]
    assert (facts[0].source.file, facts[0].source.page, facts[0].source.line) == (
        "referral_order.pdf",
        1,
        14,
    )
    assert stats.npi_fixed >= 1


def test_case_019_wrong_reread_is_still_rejected():
    """Without blur case_019's NPI reads with one digit wrong; the check digit rejects it."""
    _needs_tesseract()
    facts, stats = _npi_facts("case_019")
    assert facts == []
    assert stats.npi_retries >= 1 and stats.npi_fixed == 0
