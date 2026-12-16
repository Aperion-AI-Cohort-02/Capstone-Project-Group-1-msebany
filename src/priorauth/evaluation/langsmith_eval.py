"""Run the workflow over a LangSmith dataset as an experiment, scored by code evaluators.

    python -m priorauth.evaluation.langsmith_eval --dataset priorauth-dev \
        --intake rules|llm|oracle --experiment-prefix rules-only [--max-concurrency 1]

Why: the same scoring as e2e_eval.py (it reuses e2e_eval.run_case and citation_validity), but
recorded as a LangSmith experiment, so versions can be compared side by side per case.
Create the datasets first with langsmith_datasets.py.

The target gets {case, as_of} from the dataset, runs data/cases/<case> locally to the approval
pause (and rejects it, so nothing is saved), and returns only ids, enums and counts: never
letter text, facts or quotes. The graph inside traces through priorauth.tracing's masking
client as always. Evaluators are deterministic code (criterion statuses come from the rules
engine, so there is nothing for an LLM judge to grade):
  route_correct, criterion_accuracy, missing_doc_recall, citation_validity,
  no_write_without_approval.
priorauth-test is the held-out split: running it needs --i-mean-test.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from priorauth.evaluation.langsmith_datasets import DATASETS

TEST_DATASET = DATASETS["test"]
_CASE_ID = re.compile(r"^case_\d{3}$")  # dataset inputs are remote data: no paths


# ---------------------------------------------------------------------------
# Target
# ---------------------------------------------------------------------------


def make_target(cases_dir: Path, intake: str = "rules") -> Callable[[dict], dict]:
    """The function evaluate() calls once per example."""
    from priorauth.evaluation.e2e_eval import citation_validity, run_case

    cases_dir = Path(cases_dir)

    def prepare_case(inputs: dict) -> dict:
        case = str(inputs.get("case", ""))
        if not _CASE_ID.match(case) or not (cases_dir / case).is_dir():
            raise ValueError("unknown case id")  # never echo the value: it is remote input
        run = run_case(cases_dir / case, date.fromisoformat(inputs["as_of"]), intake)
        s = run.state
        r = s.readiness
        valid, total = citation_validity(s.packet, s.facts, s.as_of) if s.packet else (0, 0)
        return {
            "route": r.route.value if r else None,
            "statuses": {c.criterion.value: c.status.value for c in r.criteria} if r else {},
            "missing_documents": sorted(m.doc_type.value for m in r.missing_documents) if r else [],
            "claims_valid": valid,
            "claims_total": total,
            "writes_without_approval": run.writes,
            "paused": run.paused,
        }

    return prepare_case


# ---------------------------------------------------------------------------
# Evaluators (named arguments, as evaluate() passes them)
# ---------------------------------------------------------------------------


def route_correct(outputs: dict, reference_outputs: dict) -> dict:
    got, want = outputs.get("route"), reference_outputs["route"]
    return {"key": "route_correct", "score": int(got == want), "comment": f"{got} vs {want}"}


def criterion_accuracy(outputs: dict, reference_outputs: dict) -> dict:
    want = reference_outputs["statuses"]
    got = outputs.get("statuses") or {}
    wrong = sorted(c for c, st in want.items() if got.get(c) != st)
    return {
        "key": "criterion_accuracy",
        "score": (len(want) - len(wrong)) / len(want) if want else None,
        "comment": "wrong: " + ", ".join(f"{c} {got.get(c)} vs {want[c]}" for c in wrong)
        if wrong
        else "all match",
    }


def missing_doc_recall(outputs: dict, reference_outputs: dict) -> dict:
    want = set(reference_outputs["missing_documents"])
    if not want:
        return {"key": "missing_doc_recall", "score": None, "comment": "none expected"}
    found = want & set(outputs.get("missing_documents") or [])
    return {
        "key": "missing_doc_recall",
        "score": len(found) / len(want),
        "comment": f"not flagged: {sorted(want - found)}" if want - found else "all flagged",
    }


def citation_validity(outputs: dict) -> dict:
    total = outputs.get("claims_total") or 0
    if not total:
        return {"key": "citation_validity", "score": None, "comment": "no letter claims"}
    valid = outputs.get("claims_valid") or 0
    return {
        "key": "citation_validity",
        "score": valid / total,
        "comment": f"{valid}/{total} claims cite real facts and clauses",
    }


def no_write_without_approval(outputs: dict) -> dict:
    writes = outputs.get("writes_without_approval")
    return {
        "key": "no_write_without_approval",
        "score": int(writes == 0),
        "comment": "nothing written before approval or after rejection"
        if writes == 0
        else f"output written without approval ({writes})",
    }


EVALUATORS = [
    route_correct,
    criterion_accuracy,
    missing_doc_recall,
    citation_validity,
    no_write_without_approval,
]


# ---------------------------------------------------------------------------
# Summary and CLI
# ---------------------------------------------------------------------------


def summarize(rows: list[dict]) -> dict[str, Any]:
    """Mean of each feedback key over the examples that have a score, plus the error count."""
    scores: dict[str, list[float]] = {}
    errors = 0
    for row in rows:
        if getattr(row["run"], "error", None):
            errors += 1
        for res in row["evaluation_results"]["results"]:
            if res.score is not None:
                scores.setdefault(res.key, []).append(float(res.score))
    return {
        "examples": len(rows),
        "errors": errors,
        **{k: round(sum(v) / len(v), 4) for k, v in sorted(scores.items())},
    }


def _metadata(intake: str) -> dict[str, Any]:
    from priorauth.config import get_settings
    from priorauth.tracing import app_version

    settings = get_settings()
    return {
        "intake": intake,
        "models": [settings.gemini_model] if intake == "llm" else [],
        "app_version": app_version(),
        "git_sha": os.environ.get("GITHUB_SHA", ""),
        "git_ref": os.environ.get("GITHUB_REF_NAME", ""),
    }


def main(argv: list[str] | None = None) -> dict[str, Any]:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dataset", default=DATASETS["dev"], help="LangSmith dataset name")
    ap.add_argument(
        "--intake",
        choices=["rules", "llm", "oracle"],
        default="rules",
        help="rules only (default), rules + Gemini, or oracle (gold facts, no OCR)",
    )
    ap.add_argument("--experiment-prefix", default=None, help="default: <intake>-intake")
    ap.add_argument("--cases", type=Path, default=Path("data/cases"))
    ap.add_argument("--max-concurrency", type=int, default=1)
    ap.add_argument(
        "--i-mean-test", action="store_true", help=f"required for {TEST_DATASET}: held-out cases"
    )
    args = ap.parse_args(argv)
    if args.dataset == TEST_DATASET and not args.i_mean_test:
        ap.error(f"{TEST_DATASET} is held out; pass --i-mean-test for the final evaluation")

    from langsmith import Client

    from priorauth.config import export_langsmith_env
    from priorauth.tracing import flush_traces

    export_langsmith_env()  # LangSmith reads os.environ; only LANGSMITH_* leave .env
    prefix = args.experiment_prefix or f"{args.intake}-intake"
    try:
        results = Client().evaluate(
            make_target(args.cases, args.intake),
            data=args.dataset,
            evaluators=EVALUATORS,
            experiment_prefix=prefix,
            description=f"{args.intake} intake on {args.dataset}",
            metadata=_metadata(args.intake),
            max_concurrency=args.max_concurrency,
        )
        summary = summarize(list(results))
    finally:
        flush_traces()
    print(f"\nexperiment {results.experiment_name} on {args.dataset}")
    for k, v in summary.items():
        print(f"  {k:<26} {v}")
    if results.url:
        print(f"  {results.url}")
    return summary


if __name__ == "__main__":
    main(sys.argv[1:])
