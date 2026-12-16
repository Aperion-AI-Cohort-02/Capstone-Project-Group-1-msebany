"""Reviewer chat evaluation: three standard questions per case, every citation checked.

    python -m priorauth.evaluation.reviewer_eval --split dev [--answers gemini|rules]
                                                 [--limit N] [--cases data/cases] [--out reports]

Each case goes through the real rules intake (never the oracle) and the rules engine; then
agents.reviewer.answer_reviewer answers "Why is the route <route>?", "What is missing?" and
"Why is C4 <status>?". --answers gemini (default) uses the live model and needs a Gemini key;
--answers rules uses the rule-engine fallback.

Scored per answer, then overall and per question:
  * supported: an answer with at least one cited sentence (not NO_SUPPORT / NO_KEY);
  * raw citation validity: share of the IDs the model wrote that exist (before the check);
  * sentences dropped by the check (uncited, or citing only invented IDs);
  * final citation validity and uncited final sentences, re-verified here from the text the
    reviewer sees, independently of the check: must be 100% and 0, or the run exits 1;
  * fallbacks to the rules (Gemini failed), tokens and seconds.
The report holds counts only, never answer text. The test split needs --i-mean-test.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from priorauth.agents.citations import number_facts
from priorauth.agents.reviewer import (
    ReviewerReply,
    answer_from_rules,
    answer_reviewer,
    split_sentences,
    status_words,
)
from priorauth.gemini import available
from priorauth.intake.tool import intake_with_stats
from priorauth.policy.loader import clause_ids
from priorauth.rules.engine import assess
from priorauth.schemas import POLICY_ID, CaseState, CriterionId, Fact, GoldCase

QUESTION_KINDS = ("route", "missing", "c4")
_MARKER_IDS = re.compile(r"\[((?:F\d+|C\d+(?:\.\d+)*))\]")


def questions(state: CaseState) -> dict[str, str]:
    r = state.readiness
    return {
        "route": f"Why is the route {status_words(r.route)}?",
        "missing": "What is missing?",
        "c4": f"Why is C4 {status_words(r.status_of(CriterionId.C4))}?",
    }


def verify(content: str, citations: list[str], numbered: dict[str, Fact]) -> dict:
    """Re-check what the reviewer sees: every sentence has a marker, every marker and every
    citation label points at a fact or clause that exists."""
    known = clause_ids()
    ids, uncited = [], 0
    for sentence in split_sentences(content):
        found = _MARKER_IDS.findall(sentence)
        uncited += not found
        ids += found
    invalid = [i for i in ids if (i not in numbered if i[0] == "F" else i not in known)]
    labels_ok = all(
        (c.split(" ", 1)[0] in numbered)
        if c.startswith("F")
        else c.startswith(f"{POLICY_ID} §") and c.split("§", 1)[1] in known
        for c in citations
    )
    return {"ids": len(ids), "invalid": len(invalid), "uncited": uncited, "labels_ok": labels_ok}


def case_state(case_dir: Path, as_of) -> CaseState:
    documents, facts, _stats = intake_with_stats(case_dir / "documents", use_llm=False)
    return CaseState(
        case_id=case_dir.name,
        case_dir=str(case_dir / "documents"),
        as_of=as_of,
        documents=documents,
        facts=facts,
        readiness=assess(facts, documents, as_of),
    )


def score_answer(case_id: str, kind: str, reply: ReviewerReply, numbered, seconds: float) -> dict:
    c = reply.check
    supported = bool(reply.message.citations)
    v = (
        verify(reply.message.content, reply.message.citations, numbered)
        if supported
        else {"ids": 0, "invalid": 0, "uncited": 0, "labels_ok": True}
    )
    return {
        "case_id": case_id,
        "question": kind,
        "source": reply.source,
        "supported": supported,
        "raw_ids": c.raw_ids if c else 0,
        "raw_invalid_ids": len(c.invalid_ids) if c else 0,
        "sentences_kept": c.sentences_kept if c else 0,
        "sentences_dropped": c.sentences_dropped if c else 0,
        "final_ids": v["ids"],
        "final_invalid_ids": v["invalid"],
        "final_uncited_sentences": v["uncited"],
        "labels_ok": v["labels_ok"],
        "tokens": reply.usage.total,
        "seconds": round(seconds, 2),
    }


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else round(num / den, 4)


def summarize(rows: list[dict], answers: str) -> dict:
    def block(rs: list[dict]) -> dict:
        raw = sum(r["raw_ids"] for r in rs)
        final = sum(r["final_ids"] for r in rs)
        return {
            "answers": len(rs),
            "supported_rate": _ratio(sum(r["supported"] for r in rs), len(rs)),
            "raw_citation_validity": _ratio(raw - sum(r["raw_invalid_ids"] for r in rs), raw),
            "sentences_kept": sum(r["sentences_kept"] for r in rs),
            "sentences_dropped": sum(r["sentences_dropped"] for r in rs),
            "final_citation_validity": _ratio(
                final - sum(r["final_invalid_ids"] for r in rs), final
            ),
            "final_uncited_sentences": sum(r["final_uncited_sentences"] for r in rs),
            "bad_labels": sum(not r["labels_ok"] for r in rs),
            "rules_fallbacks": sum(r["source"] == "rules" for r in rs)
            if answers == "gemini"
            else 0,
            "tokens": sum(r["tokens"] for r in rs),
            "seconds": round(sum(r["seconds"] for r in rs), 1),
        }

    out = block(rows)
    out["cases"] = len({r["case_id"] for r in rows})
    out["by_question"] = {k: block([r for r in rows if r["question"] == k]) for k in QUESTION_KINDS}
    out["all_citations_valid"] = (
        out["final_citation_validity"] in (None, 1.0)
        and out["final_uncited_sentences"] == 0
        and out["bad_labels"] == 0
    )
    return out


def main(argv: list[str] | None = None, *, client=None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    ap.add_argument("--answers", choices=["gemini", "rules"], default="gemini")
    ap.add_argument("--limit", type=int, default=None, help="only the first N cases")
    ap.add_argument("--cases", type=Path, default=Path("data/cases"))
    ap.add_argument("--out", type=Path, default=Path("reports"))
    ap.add_argument(
        "--i-mean-test", action="store_true", help="required for --split test: the held-out cases"
    )
    args = ap.parse_args(argv)
    if args.split == "test" and not args.i_mean_test:
        ap.error("the test split is held out; pass --i-mean-test for the final evaluation")
    if args.answers == "gemini" and client is None and not available():
        ap.error("--answers gemini needs GEMINI_API_KEY (or use --answers rules)")

    case_dirs = []
    for case_dir in sorted(args.cases.glob("case_*")):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        if gold.split == args.split:
            case_dirs.append((case_dir, gold.as_of))  # gold: split and as_of only
    if args.limit is not None:
        case_dirs = case_dirs[: args.limit]

    rows = []
    for case_dir, as_of in case_dirs:
        s = case_state(case_dir, as_of)
        numbered = number_facts(s.facts)
        for kind, q in questions(s).items():
            started = time.perf_counter()
            if args.answers == "rules":  # even with a key set: the offline baseline
                reply = answer_from_rules(s, q)
            else:
                reply = answer_reviewer(s, q, client=client)
            rows.append(
                score_answer(s.case_id, kind, reply, numbered, time.perf_counter() - started)
            )
        done = rows[-len(QUESTION_KINDS) :]
        print(
            f"{s.case_id}: route {s.readiness.route.value}, "
            + ", ".join(
                f"{r['question']} {'ok' if r['supported'] else 'NO SUPPORT'}"
                f" ({r['sentences_kept']} kept, {r['sentences_dropped']} dropped)"
                for r in done
            ),
            flush=True,
        )

    summary = summarize(rows, args.answers)
    print(f"\nreviewer chat {args.split} ({args.answers}): {summary['cases']} cases")
    for k in ("supported_rate", "raw_citation_validity", "final_citation_validity"):
        print(f"  {k:<24} {summary[k]}")
    print(
        f"  sentences dropped        {summary['sentences_dropped']}"
        f"  uncited final {summary['final_uncited_sentences']}"
        f"  fallbacks {summary['rules_fallbacks']}  tokens {summary['tokens']}"
    )
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"reviewer_{args.split}_{args.answers}.json"
    payload = {"split": args.split, "answers": args.answers, "limit": args.limit}
    payload |= {"summary": summary, "answers_scored": rows}
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return summary


if __name__ == "__main__":
    summary = main(sys.argv[1:])
    sys.exit(0 if summary["all_citations_valid"] else 1)
