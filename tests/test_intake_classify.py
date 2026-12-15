import shutil
from pathlib import Path

import pytest

pytest.importorskip("sklearn")
pytest.importorskip("pdfplumber")

from priorauth.intake.classify import MODEL_PATH, classify, prepare, train
from priorauth.intake.text import DocText, Line, read_document, tesseract_available
from priorauth.schemas import DocumentType, GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"
D = DocumentType


def _doc(text: str) -> DocText:
    return DocText("x.pdf", [Line(1, i, t) for i, t in enumerate(text.splitlines(), 1)],
                   False, False, 1)


def test_prepare_collapses_digits():
    assert prepare("Visit 12 on 10/25/2026") == "visit 00 on 00/00/0000"


def test_model_classifies_dev_cases():
    assert MODEL_PATH.exists(), "train it: python -m priorauth.intake.train_classifier"
    ok = total = 0
    wrong = []
    for case_dir in sorted(CASES.glob("case_*")):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        if gold.split != "dev":
            continue
        for f, t in gold.document_types.items():
            path = case_dir / "documents" / f
            needs_ocr = f.endswith(".png") or f in gold.details.get("scanned_files", {})
            if not path.exists() or (needs_ocr and not tesseract_available()):
                continue
            got, _ = classify(read_document(path))
            total += 1
            ok += got is t
            if got is not t:
                wrong.append((case_dir.name, f, got))
    assert total and ok / total >= 0.95, wrong


def test_never_uses_file_name(tmp_path):
    shutil.copy(CASES / "case_001" / "documents" / "referral_order.pdf",
                tmp_path / "clinical_note.pdf")
    got, p = classify(read_document(tmp_path / "clinical_note.pdf"))
    assert got is D.REFERRAL_ORDER and p >= 0.5


def test_empty_text_is_other():
    assert classify(DocText("x.pdf", [], False, False, 1)) == (D.OTHER, 0.0)


def test_low_confidence_is_other():
    model = train(["alpha beta gamma", "alpha beta delta", "omega psi chi", "omega psi phi"],
                  [D.REFERRAL_ORDER, D.REFERRAL_ORDER, D.CLINICAL_NOTE, D.CLINICAL_NOTE])
    assert classify(_doc("alpha beta"), model=model)[0] is D.REFERRAL_ORDER
    assert classify(_doc("nothing in common"), model=model)[0] is D.OTHER


def test_train_small():
    texts = {D.REFERRAL_ORDER: "outpatient imaging order referral requested study",
             D.CLINICAL_NOTE: "progress note history of present illness examination",
             D.THERAPY_RECORD: "physical therapy discharge summary visit log",
             D.INSURANCE_CARD: "member id group plan type effective coverage through",
             D.ELIGIBILITY_RECORD: "eligibility verification verified on status active",
             D.PRIOR_IMAGING_REPORT: "mri lumbar spine date of exam impression"}
    model = train([t for t in texts.values() for _ in (0, 1)],
                  [k for k in texts for _ in (0, 1)])
    for k, t in texts.items():
        assert classify(_doc(t), model=model)[0] is k
