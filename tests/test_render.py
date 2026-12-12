from pathlib import Path

import pytest

pytest.importorskip("reportlab")
pytest.importorskip("docx")
pytest.importorskip("PIL")
pdfplumber = pytest.importorskip("pdfplumber")

import docx

from priorauth.generator.render import render_case, visit_dates
from priorauth.schemas import GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def _read_lines(path: Path) -> dict[tuple[int | None, int], str]:
    """Read a rendered file back using the line convention in render.py."""
    if path.suffix == ".pdf":
        out = {}
        with pdfplumber.open(path) as pdf:
            for p, page in enumerate(pdf.pages, 1):
                for i, text in enumerate((page.extract_text() or "").splitlines(), 1):
                    out[(p, i)] = text
        return out
    if path.suffix == ".docx":
        paras = [p.text for p in docx.Document(str(path)).paragraphs if p.text.strip()]
        return {(None, i): t for i, t in enumerate(paras, 1)}
    raise ValueError(path)


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    out = tmp_path_factory.mktemp("case_001")
    gold = GoldCase.model_validate_json((CASES / "case_001" / "gold.json").read_text("utf-8"))
    return gold, out, render_case(CASES / "case_001", out_dir=out)


def test_all_documents_written(rendered):
    gold, out, _ = rendered
    for name in gold.document_types:
        assert (out / "documents" / name).stat().st_size > 0
    assert (out / "sources.json").exists()


def test_every_gold_fact_has_a_source(rendered):
    gold, _, sources = rendered
    assert set(gold.facts) <= set(sources), set(gold.facts) - set(sources)


def test_source_lines_match_file_contents(rendered):
    _, out, sources = rendered
    cache: dict[str, dict] = {}
    for fact, refs in sources.items():
        for ref in refs:
            if ref.file.endswith(".png"):
                continue  # needs OCR; checked by the intake tests
            lines = cache.setdefault(ref.file, _read_lines(out / "documents" / ref.file))
            got = lines.get((ref.page, ref.line))
            assert got is not None, f"{fact}: no line at {ref.label()}"
            assert " ".join(got.split()) == " ".join(ref.quote.split()), f"{fact} @ {ref.label()}"


def test_therapy_visits_span_gold_dates():
    v = visit_dates("2026-09-15", "2026-11-07", 12)
    assert len(v) == len(set(v)) == 12
    assert v[0].isoformat() == "2026-09-15" and v[-1].isoformat() == "2026-11-07"
