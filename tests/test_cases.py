"""Checks over the committed dataset in data/cases (built by priorauth.generator.build)."""

import json
from collections import Counter
from pathlib import Path

import pytest
from helpers import assert_sources_match

from priorauth.intake.oracle import oracle_intake
from priorauth.rules.engine import assess
from priorauth.schemas import CaseCategory, GoldCase, SourceRef

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
CASE_DIRS = sorted(p for p in CASES.iterdir() if (p / "gold.json").exists())


def _gold(case_dir: Path) -> GoldCase:
    return GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_rules_match_gold(case_dir):
    gold = _gold(case_dir)
    documents, facts = oracle_intake(case_dir / "documents")
    readiness = assess(facts, documents, gold.as_of)
    got = {c.criterion: c.status for c in readiness.criteria}
    wrong = [
        f"{case_dir.name}: {cid} gold={gold.criteria[cid]} rules={got[cid]}"
        for cid in gold.criteria
        if gold.criteria[cid] != got[cid]
    ]
    if readiness.route != gold.route:
        wrong.append(f"{case_dir.name}: route gold={gold.route} rules={readiness.route}")
    assert not wrong, "\n".join(wrong)
    assert {m.doc_type for m in readiness.missing_documents} == set(gold.missing_documents)


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_sources_match_files(case_dir):
    pytest.importorskip("pdfplumber")  # only these file checks need it; the rules check does not
    gold = _gold(case_dir)
    raw = json.loads((case_dir / "sources.json").read_text("utf-8"))
    sources = {k: [SourceRef(**r) for r in v] for k, v in raw.items()}
    scanned = frozenset(gold.details.get("scanned_files", {}))
    assert_sources_match(sources, case_dir / "documents", case_dir / "clean", scanned)


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_scanned_files_have_no_text(case_dir):
    pdfplumber = pytest.importorskip("pdfplumber")
    for name in _gold(case_dir).details.get("scanned_files", {}):
        with pdfplumber.open(case_dir / "documents" / name) as pdf:
            assert not "".join(p.extract_text() or "" for p in pdf.pages).strip(), name


def test_dataset_totals():
    golds = [_gold(p) for p in CASE_DIRS]
    assert len(golds) == 40
    assert Counter(g.category for g in golds) == {
        CaseCategory.COMPLETE: 15,
        CaseCategory.RED_FLAG: 10,
        CaseCategory.MISSING_DOCUMENTS: 10,
        CaseCategory.CONFLICTING_DATES: 5,
    }
    assert Counter(g.split for g in golds) == {"dev": 15, "test": 25}
    assert sum(g.has_prompt_injection for g in golds) == 5
    files = sum(len(g.document_types) for g in golds)
    scanned = sum(len(g.details.get("scanned_files", {})) for g in golds)
    assert 0.35 <= scanned / files <= 0.45
    for g, p in zip(golds, CASE_DIRS, strict=True):
        assert sorted(f.name for f in (p / "documents").iterdir()) == sorted(g.document_types)
