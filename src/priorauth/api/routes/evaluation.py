"""GET /evaluation/summary: the Evaluation page's numbers, from reports/*.json.

HTTP only: the grading lives in service/evaluation.py. Each report's "summary" block, the graded
proposal metrics, the rules vs rules + Gemini comparison and the route misses are sent; per-case
rows stay on disk. Reports without a summary (e.g. risk.json) are skipped in "reports".
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends

from priorauth.api.deps import require, settings_dep
from priorauth.api.models import EvaluationSummary
from priorauth.config import Settings
from priorauth.service.evaluation import evaluation_summary

router = APIRouter(tags=["evaluation"])

REPORTS_DIR = Path("reports")


@router.get(
    "/evaluation/summary",
    dependencies=[Depends(require("evaluation:read"))],
    response_model=EvaluationSummary,
)
def get_evaluation_summary(
    settings: Annotated[Settings, Depends(settings_dep)],
) -> EvaluationSummary:
    return EvaluationSummary.model_validate(
        evaluation_summary(REPORTS_DIR, settings.langsmith_compare_url)
    )
