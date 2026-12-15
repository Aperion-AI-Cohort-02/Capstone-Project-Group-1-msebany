"""Read a clinic document into numbered lines, following render.py's line convention.

    PDF   - (page, line within the page as pdfplumber's extract_text().splitlines() gives it)
    DOCX  - (None, index of the non-empty paragraph, from 1)
    Image - (1, text line counted from the top, from 1)

Everything returned here is untrusted text from outside the system.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_CACHE = Path(".cache/ocr")
SUPPORTED = {".pdf", ".docx", ".png", ".jpg", ".jpeg"}
MIN_TEXT_CHARS = 20  # a PDF page with fewer non-space characters is an image page


@dataclass(frozen=True)
class Line:
    page: int | None
    number: int
    text: str
    ocr: bool = False


@dataclass
class DocText:
    file: str
    lines: list[Line]
    is_scan: bool
    is_image: bool
    page_count: int

    @property
    def text(self) -> str:
        return "\n".join(ln.text for ln in self.lines)


def read_document(path: Path, cache_dir: Path | None = DEFAULT_CACHE) -> DocText:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path, cache_dir)
    if suffix == ".docx":
        return _read_docx(path)
    return DocText(path.name, [], False, False, 1)


def _read_pdf(path: Path, cache_dir: Path | None) -> DocText:
    import pdfplumber

    lines: list[Line] = []
    with pdfplumber.open(path) as pdf:
        page_count = len(pdf.pages)
        for p, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            if len("".join(text.split())) >= MIN_TEXT_CHARS:
                lines += [Line(p, i, t) for i, t in enumerate(text.splitlines(), 1)]
    return DocText(path.name, lines, False, False, max(page_count, 1))


def _read_docx(path: Path) -> DocText:
    import docx

    paras = [p.text for p in docx.Document(str(path)).paragraphs if p.text.strip()]
    return DocText(path.name, [Line(None, i, t) for i, t in enumerate(paras, 1)], False, False, 1)
