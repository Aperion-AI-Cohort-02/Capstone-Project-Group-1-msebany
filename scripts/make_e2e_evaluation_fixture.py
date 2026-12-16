"""Write frontend/e2e/fixtures/evaluation_dev.json: GET /evaluation/summary's body for the
committed reports/, for the Evaluation page's e2e test (frontend/e2e/evaluation.spec.ts).

Why: the test mocks the backend in the browser, but "the page shows the current dev numbers"
is only worth checking against the numbers the API really sends. So the body comes from the
real service over reports/ (aggregate numbers only, never per-case rows or gold.json), and
tests/api/test_evaluation.py fails when it no longer matches.

Run after re-running an evaluation:
    python -m uv run --no-sync python scripts/make_e2e_evaluation_fixture.py
"""

from __future__ import annotations

import json
from pathlib import Path

from priorauth.api.models import EvaluationSummary
from priorauth.service.evaluation import evaluation_summary

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "frontend" / "e2e" / "fixtures" / "evaluation_dev.json"


def build() -> dict:
    body = EvaluationSummary.model_validate(evaluation_summary(ROOT / "reports"))
    return body.model_dump(mode="json")


def main() -> None:
    OUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
