"""Shared test helpers for reading rendered case files back."""

from __future__ import annotations

from pathlib import Path

from priorauth.schemas import SourceRef


def read_lines(path: Path) -> dict[tuple[int | None, int], str]:
    """Read a rendered file back using the line convention in render.py."""
    if path.suffix == ".pdf":
        import pdfplumber

        out = {}
        with pdfplumber.open(path) as pdf:
            for p, page in enumerate(pdf.pages, 1):
                for i, text in enumerate((page.extract_text() or "").splitlines(), 1):
                    out[(p, i)] = text
        return out
    if path.suffix == ".docx":
        import docx

        paras = [p.text for p in docx.Document(str(path)).paragraphs if p.text.strip()]
        return {(None, i): t for i, t in enumerate(paras, 1)}
    raise ValueError(path)


def assert_sources_match(sources: dict[str, list[SourceRef]], docs_dir: Path,
                         clean_dir: Path | None = None,
                         scanned: frozenset[str] = frozenset()) -> None:
    """Every source's quote must be the text at its page/line (PNG files are skipped)."""
    cache: dict[str, dict] = {}
    for fact, refs in sources.items():
        for ref in refs:
            if ref.file.endswith(".png"):
                continue  # needs OCR; checked by the intake tests
            folder = clean_dir if ref.file in scanned else docs_dir
            lines = cache.setdefault(ref.file, read_lines(folder / ref.file))
            got = lines.get((ref.page, ref.line))
            assert got is not None, f"{fact}: no line at {ref.label()}"
            assert " ".join(got.split()) == " ".join(ref.quote.split()), f"{fact} @ {ref.label()}"
