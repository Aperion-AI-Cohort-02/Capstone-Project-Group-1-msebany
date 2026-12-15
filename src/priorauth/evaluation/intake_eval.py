"""Score the intake tool against the cases' answer keys.

    python -m priorauth.evaluation.intake_eval --split dev [--llm | --no-llm] [--out reports]

Facts are scored against expected_facts() (one entry per place a fact is written, with the
value as written there), never gold.facts directly. Also scored: citations, document types,
and what matters downstream: the route and criteria the rules engine reaches on intake's
output. The test split is held out: running it needs --i-mean-test.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

from priorauth.evaluation.gold import expected_facts
from priorauth.intake.tool import IntakeStats, intake_with_stats
from priorauth.rules.engine import assess
from priorauth.schemas import CaseDocument, DocumentType, Fact, GoldCase

Kind = Literal["clean", "scan", "image"]
CITE_TOLERANCE = {"clean": 0, "scan": 2}  # lines; any line counts on an image card


@dataclass
class FactResult:
    name: str
    file: str
    expected: Any
    got: Any | None
    value_ok: bool
    cite_ok: bool
    kind: Kind
    doc_type: str = ""


@dataclass
class CaseScore:
    case_id: str
    facts: list[FactResult]
    extra: list[Fact]
    doc_type_ok: dict[str, bool]
    route_expected: str
    route_got: str
    criteria_ok: dict[str, bool]
    injection_cited: bool
    stats: IntakeStats = field(default_factory=IntakeStats)


def values_equal(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(map(str, a)) == sorted(map(str, b))
    return a == b


def _kind(file: str, gold: GoldCase) -> Kind:
    if file in gold.details.get("scanned_files", {}):
        return "scan"
    return "image" if file.lower().endswith((".png", ".jpg", ".jpeg")) else "clean"


def _cite_ok(kind: Kind, exp_page, exp_line, got: Fact) -> bool:
    if kind == "image":
        return True
    return (
        got.source.page == exp_page
        and got.source.line is not None
        and abs(got.source.line - exp_line) <= CITE_TOLERANCE[kind]
    )


def score_case(case_dir: Path, documents: list[CaseDocument], facts: list[Fact]) -> CaseScore:
    case_dir = Path(case_dir)
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text(encoding="utf-8"))
    expected = expected_facts(case_dir)

    results = []
    for e in expected:
        kind = _kind(e.source.file, gold)
        same = [f for f in facts if f.name == e.name and f.source.file == e.source.file]
        right = [f for f in same if values_equal(f.value, e.value)]
        best = min(
            right, key=lambda f: abs((f.source.line or 0) - (e.source.line or 0)), default=None
        )
        results.append(
            FactResult(
                name=e.name,
                file=e.source.file,
                expected=e.value,
                got=best.value if best else (same[0].value if same else None),
                value_ok=best is not None,
                cite_ok=best is not None and _cite_ok(kind, e.source.page, e.source.line, best),
                kind=kind,
                doc_type=gold.document_types.get(e.source.file, DocumentType.OTHER).value,
            )
        )

    expected_keys = {(e.name, e.source.file) for e in expected}
    extra = [f for f in facts if (f.name, f.source.file) not in expected_keys]
    doc_type_ok = {
        d.file: d.doc_type is gold.document_types.get(d.file, DocumentType.OTHER) for d in documents
    }
    readiness = assess(facts, documents, gold.as_of)
    got_status = {c.criterion: c.status for c in readiness.criteria}
    criteria_ok = {cid.value: got_status.get(cid) == st for cid, st in gold.criteria.items()}
    injection = (gold.details.get("injection") or {}).get("text", "")
    cited = bool(injection) and any(injection[:40] in (f.source.quote or "") for f in facts)
    return CaseScore(
        gold.case_id,
        results,
        extra,
        doc_type_ok,
        gold.route.value,
        readiness.route.value,
        criteria_ok,
        cited,
    )


def _rate(ok: int, n: int) -> float | None:
    return round(ok / n, 4) if n else None


def summarize(scores: list[CaseScore]) -> dict:
    facts = [r for s in scores for r in s.facts]
    found = [r for r in facts if r.value_ok]

    def group(key) -> dict:
        out: dict[str, list[FactResult]] = defaultdict(list)
        for r in facts:
            out[key(r)].append(r)
        return {
            k: {
                "n": len(v),
                "accuracy": _rate(sum(r.value_ok for r in v), len(v)),
                "citation": _rate(sum(r.cite_ok for r in v), sum(r.value_ok for r in v)),
            }
            for k, v in sorted(out.items())
        }

    docs = [ok for s in scores for ok in s.doc_type_ok.values()]
    crit = [ok for s in scores for ok in s.criteria_ok.values()]
    return {
        "cases": len(scores),
        "fact_accuracy": _rate(len(found), len(facts)),
        "citation_accuracy": _rate(sum(r.cite_ok for r in found), len(found)),
        "doc_type_accuracy": _rate(sum(docs), len(docs)),
        "route_agreement": _rate(sum(s.route_got == s.route_expected for s in scores), len(scores)),
        "criterion_agreement": _rate(sum(crit), len(crit)),
        "by_fact": group(lambda r: r.name),
        "by_kind": group(lambda r: r.kind),
        "by_doc_type": group(lambda r: r.doc_type),
        "injection_cited_cases": [s.case_id for s in scores if s.injection_cited],
        "extra_facts": sum(len(s.extra) for s in scores),
        "wrong": [
            {
                "case": s.case_id,
                "fact": r.name,
                "file": r.file,
                "kind": r.kind,
                "expected": r.expected,
                "got": r.got,
            }
            for s in scores
            for r in s.facts
            if not r.value_ok
        ],
        "routes": [
            {"case": s.case_id, "expected": s.route_expected, "got": s.route_got}
            for s in scores
            if s.route_got != s.route_expected
        ],
        "tokens": {
            "input": sum(s.stats.input_tokens for s in scores),
            "output": sum(s.stats.output_tokens for s in scores),
            "llm_calls": sum(s.stats.llm_calls for s in scores),
            "llm_facts": sum(s.stats.llm_facts for s in scores),
            "llm_dropped": sum(s.stats.llm_dropped for s in scores),
        },
        "seconds": round(sum(s.stats.seconds for s in scores), 1),
    }


def _print(summary: dict, title: str) -> None:
    def pct(v):
        return "n/a" if v is None else f"{100 * v:5.1f}%"

    print(f"\n{title}: {summary['cases']} cases")
    for k in (
        "fact_accuracy",
        "citation_accuracy",
        "doc_type_accuracy",
        "route_agreement",
        "criterion_agreement",
    ):
        print(f"  {k:<20} {pct(summary[k])}")
    print("  by kind:")
    for k, v in summary["by_kind"].items():
        print(
            f"    {k:<8} n={v['n']:<4} facts {pct(v['accuracy'])}  citations {pct(v['citation'])}"
        )
    weak = [(k, v) for k, v in summary["by_fact"].items() if (v["accuracy"] or 0) < 1]
    if weak:
        print("  facts below 100%:")
        for k, v in sorted(weak, key=lambda kv: kv[1]["accuracy"] or 0):
            print(f"    {k:<24} {pct(v['accuracy'])} (n={v['n']})")
    print(f"  route disagreements: {summary['routes'] or 'none'}")
    print(f"  injection lines cited: {summary['injection_cited_cases'] or 'none'}")
    print(f"  tokens: {summary['tokens']}  time: {summary['seconds']} s")


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["dev", "test"], required=True)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--llm", dest="llm", action="store_true", help="use Gemini for gaps")
    mode.add_argument("--no-llm", dest="llm", action="store_false", help="rules only (default)")
    ap.add_argument("--cases", type=Path, default=Path("data/cases"))
    ap.add_argument("--out", type=Path, default=Path("reports"))
    ap.add_argument(
        "--i-mean-test", action="store_true", help="required for --split test: the held-out cases"
    )
    args = ap.parse_args(argv)
    if args.split == "test" and not args.i_mean_test:
        ap.error("the test split is held out; pass --i-mean-test for the final evaluation")

    scores = []
    for case_dir in sorted(args.cases.glob("case_*")):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        if gold.split != args.split:
            continue
        documents, facts, stats = intake_with_stats(case_dir / "documents", use_llm=args.llm)
        score = score_case(case_dir, documents, facts)
        score.stats = stats
        scores.append(score)
        print(
            f"{gold.case_id}: {sum(r.value_ok for r in score.facts)}/{len(score.facts)} "
            f"facts, route {score.route_got} (gold {score.route_expected})",
            flush=True,
        )

    summary = summarize(scores)
    mode_name = "llm" if args.llm else "rules"
    _print(summary, f"intake {args.split} ({mode_name})")
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"intake_{args.split}_{mode_name}.json"
    payload = {
        "split": args.split,
        "mode": mode_name,
        "summary": summary,
        "cases": [{**asdict(s), "extra": [f.model_dump() for f in s.extra]} for s in scores],
    }
    out.write_text(json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8")
    print(f"wrote {out}")
    return summary


if __name__ == "__main__":
    main(sys.argv[1:])
