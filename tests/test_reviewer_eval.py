"""The reviewer chat evaluation script, offline: rules answers and FakeGemini answers."""

import json
from pathlib import Path

import pytest

pytest.importorskip("pdfplumber")  # the real rules intake reads the documents

from fakes import FakeGemini

from priorauth.evaluation.reviewer_eval import QUESTION_KINDS, main, verify
from priorauth.schemas import Fact, SourceRef

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def test_rules_answers_all_valid(tmp_path):
    summary = main(
        ["--split", "dev", "--answers", "rules", "--limit", "2", "--cases", str(CASES),
         "--out", str(tmp_path)]
    )  # fmt: skip
    assert summary["cases"] == 2 and summary["answers"] == 2 * len(QUESTION_KINDS)
    assert summary["all_citations_valid"]
    assert summary["final_citation_validity"] == 1.0 and summary["final_uncited_sentences"] == 0
    assert summary["supported_rate"] == 1.0 and summary["tokens"] == 0
    report = json.loads((tmp_path / "reviewer_dev_rules.json").read_text("utf-8"))
    assert set(report["summary"]["by_question"]) == set(QUESTION_KINDS)
    # Counts only: no answer text in the report.
    row_keys = set(report["answers_scored"][0])
    assert not row_keys & {"content", "answer", "text", "citations"}


def test_gemini_answers_scored_before_and_after_the_check(tmp_path):
    answer = json.dumps({"answer": "Real [F1][C7.1]. Invented [F999]. Uncited."})
    fake = FakeGemini([answer] * len(QUESTION_KINDS))
    summary = main(
        ["--split", "dev", "--limit", "1", "--cases", str(CASES), "--out", str(tmp_path)],
        client=fake,
    )
    assert summary["all_citations_valid"]
    assert summary["raw_citation_validity"] == round(2 / 3, 4)  # F1, C7.1 ok; F999 invented
    assert summary["sentences_dropped"] == 2 * len(QUESTION_KINDS)
    assert summary["tokens"] == 120 * len(QUESTION_KINDS)
    assert (tmp_path / "reviewer_dev_gemini.json").exists()


def test_gemini_without_key_is_an_error(tmp_path):
    with pytest.raises(SystemExit):
        main(["--split", "dev", "--limit", "1", "--out", str(tmp_path)])


def test_test_split_needs_the_flag(tmp_path):
    with pytest.raises(SystemExit):
        main(["--split", "test", "--answers", "rules", "--out", str(tmp_path)])


def test_verify_catches_what_the_check_should_have_removed():
    numbered = {"F1": Fact(name="member_id", value="X", source=SourceRef(file="a.png"))}
    v = verify("Ok [F1]. Bad [F2]. None.", ["F1 a.png", "CRHP-RAD-014 §C9.9"], numbered)
    assert v == {"ids": 2, "invalid": 1, "uncited": 1, "labels_ok": False}
