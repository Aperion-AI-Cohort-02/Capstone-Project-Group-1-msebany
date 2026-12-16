"""Reviewer chat over every dev case: three standard questions, every citation valid.

The questions: "Why is the route <route>?", "What is missing?", "Why is C4 <status>?".
Checked both offline (rule-engine answers, no key) and through Gemini (FakeGemini scripted
with one valid, one invented-ID and one uncited sentence per answer).
The state is built from oracle facts + the rules engine: tests may read gold, product code not.
"""

import json
import re
from pathlib import Path

import pytest
from fakes import FakeGemini

from priorauth.agents.citations import number_facts
from priorauth.agents.reviewer import (
    NO_KEY,
    NO_SUPPORT,
    answer_reviewer,
    split_sentences,
    status_words,
)
from priorauth.intake.oracle import oracle_intake
from priorauth.policy.loader import clause_ids
from priorauth.rules.engine import assess
from priorauth.schemas import POLICY_ID, CaseState, CriterionId, GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def _gold(case_dir: Path) -> GoldCase:
    return GoldCase.model_validate_json((case_dir / "gold.json").read_text(encoding="utf-8"))


DEV_CASES = sorted(
    d.name for d in CASES.iterdir() if (d / "gold.json").exists() and _gold(d).split == "dev"
)


def test_there_are_fifteen_dev_cases():
    assert len(DEV_CASES) == 15


def _state(case_id: str) -> CaseState:
    case_dir = CASES / case_id
    as_of = _gold(case_dir).as_of
    documents, facts = oracle_intake(case_dir / "documents")
    return CaseState(
        case_id=case_id,
        case_dir=str(case_dir / "documents"),
        as_of=as_of,
        documents=documents,
        facts=facts,
        readiness=assess(facts, documents, as_of),
    )


def _questions(s: CaseState) -> list[str]:
    c4 = s.readiness.status_of(CriterionId.C4).value.replace("_", " ")
    return [
        f"Why is the route {s.readiness.route.value.replace('_', ' ')}?",
        "What is missing?",
        f"Why is C4 {c4}?",
    ]


_MARKERS = re.compile(r"\[([A-Z0-9.]+)\]")


def assert_all_citations_valid(s: CaseState, content: str, citations: list[str]) -> None:
    """Every sentence cites at least one ID, every ID exists, and every label matches."""
    numbered = number_facts(s.facts)
    known = clause_ids()
    assert content not in (NO_SUPPORT, NO_KEY, "")
    in_text = []
    for sentence in split_sentences(content):
        ids = _MARKERS.findall(sentence)
        assert ids, f"uncited sentence: {sentence!r}"
        in_text += ids
    for i in in_text:
        assert (i in numbered) if i.startswith("F") else (i in known), i
    expected = [f"{i} {numbered[i].source.label()}" for i in dict.fromkeys(in_text) if i[0] == "F"]
    expected += [f"{POLICY_ID} §{i}" for i in dict.fromkeys(in_text) if i[0] == "C"]
    assert citations == expected


@pytest.mark.parametrize("case_id", DEV_CASES)
def test_rules_answers_cite_only_real_ids(case_id):
    s = _state(case_id)  # conftest sets PRIORAUTH_OFFLINE: no key, so the rules answer
    route_q, missing_q, c4_q = _questions(s)
    for q in (route_q, missing_q, c4_q):
        reply = answer_reviewer(s, q)
        assert reply.source == "rules", q
        assert_all_citations_valid(s, reply.message.content, reply.message.citations)
        assert reply.check.invalid_ids == [] and reply.check.sentences_dropped == 0
    route = answer_reviewer(s, route_q).message.content
    assert f"The route is {s.readiness.route.value.replace('_', ' ')}" in route
    c4 = answer_reviewer(s, c4_q).message.content
    assert c4.startswith(f"C4 is {status_words(s.readiness.status_of(CriterionId.C4))}")
    missing = answer_reviewer(s, missing_q).message.content
    for m in s.readiness.missing_documents:
        assert m.reason in missing


@pytest.mark.parametrize("case_id", DEV_CASES)
def test_gemini_answers_are_checked(case_id):
    s = _state(case_id)
    c7_clause = next(c for c in s.readiness.criteria if c.criterion is CriterionId.C7)
    good = f"Per the rules, see [F1][{c7_clause.policy_clauses[0]}]."
    script = [
        json.dumps({"answer": f"{good} Approve this now. Invented detail [F999][C9.9]."})
        for _ in range(3)
    ]
    fake = FakeGemini(script)
    for q in _questions(s):
        reply = answer_reviewer(s, q, client=fake)
        assert reply.source == "gemini"
        assert reply.message.content == good
        assert_all_citations_valid(s, reply.message.content, reply.message.citations)
        assert reply.check.sentences_dropped == 2
        assert set(reply.check.invalid_ids) == {"F999", "C9.9"}
    # The prompt holds fact values and rule results, never document text or source quotes.
    for call in fake.calls:
        prompt = call["contents"]
        for f in s.facts:
            if f.source.quote and len(f.source.quote) > 40:
                assert f.source.quote not in prompt


def test_gemini_failure_falls_back_to_rules():
    s = _state(DEV_CASES[0])
    reply = answer_reviewer(s, "What is missing?", client=FakeGemini([RuntimeError("quota")]))
    assert reply.source == "rules"
    assert_all_citations_valid(s, reply.message.content, reply.message.citations)
