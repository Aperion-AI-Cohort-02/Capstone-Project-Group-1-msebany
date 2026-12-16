"""GET /evaluation/summary: the metrics page's numbers, from reports/*.json.

Only each report's "summary" block is sent; per-case rows stay on disk. Reports without a
summary (e.g. risk.json, a training report) are skipped.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from fastapi import APIRouter

from priorauth.api.models import EvaluationSummary

log = logging.getLogger(__name__)
router = APIRouter(tags=["evaluation"])

REPORTS_DIR = Path("reports")


def read_summaries(reports_dir: Path) -> dict[str, dict]:
    out: dict[str, dict] = {}
    if not reports_dir.is_dir():
        return out
    for path in sorted(reports_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            log.warning("report %s unreadable: %s", path.name, type(e).__name__)
            continue
        if isinstance(data, dict) and isinstance(data.get("summary"), dict):
            out[path.stem] = data["summary"]
    return out


@router.get("/evaluation/summary", response_model=EvaluationSummary)
def get_evaluation_summary() -> EvaluationSummary:
    return EvaluationSummary(reports=read_summaries(REPORTS_DIR))
