"""Score a prepared packet's return risk with the saved model and explain it with SHAP.

score() never raises: if the model file, xgboost or shap is unavailable, or scoring
fails, it logs a warning and returns None, so the pipeline runs without the ML extra.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Any

from priorauth.risk.features import features
from priorauth.schemas import CaseDocument, Fact, Readiness, RiskFactor, RiskScore

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parent / "models" / "risk.joblib"
TOP_FACTORS = 3


def risk_label(probability: float) -> str:
    if probability < 0.33:
        return "low"
    return "medium" if probability < 0.66 else "high"


class _Scorer:
    def __init__(self, bundle: dict[str, Any]):
        import shap

        self.model = bundle["model"]
        self.name: str = bundle["model_name"]
        self.features: list[str] = bundle["features"]
        if self.name == "xgboost":
            self.explainer = shap.TreeExplainer(self.model)
            self.transform = lambda X: X
        else:  # scaler + logistic regression pipeline
            scaler, lr = self.model[:-1], self.model[-1]
            self.transform = scaler.transform
            self.explainer = shap.LinearExplainer(lr, scaler.transform(bundle["background"]))

    def __call__(self, row: dict[str, float]) -> RiskScore:
        import pandas as pd

        X = pd.DataFrame([row], columns=self.features)
        p = float(self.model.predict_proba(X)[0, 1])
        values = self.explainer.shap_values(self.transform(X))
        values = values[0] if getattr(values, "ndim", 1) == 2 else values
        ranked = sorted(
            zip(self.features, (float(v) for v in values), strict=True),
            key=lambda fv: (-abs(fv[1]), fv[0]),
        )
        return RiskScore(
            probability=min(1.0, max(0.0, p)),
            label=risk_label(p),
            model_name=self.name,
            top_factors=[
                RiskFactor(feature=f, contribution=round(v, 4)) for f, v in ranked[:TOP_FACTORS]
            ],
        )


@lru_cache(maxsize=4)
def _load(path: str) -> _Scorer | None:
    if not Path(path).exists():
        log.warning("Risk model not found at %s; run python -m priorauth.risk.train", path)
        return None
    try:
        import joblib

        return _Scorer(joblib.load(path))
    except ImportError as e:
        log.warning("Risk model unavailable (%s); install the 'ml' extra", e)
    except Exception as e:  # noqa: BLE001 - scoring is advisory and must not stop a run
        log.warning("Risk model could not be loaded from %s: %s", path, e)
    return None


def score(
    readiness: Readiness, facts: list[Fact], documents: list[CaseDocument]
) -> RiskScore | None:
    """Probability the payer returns this packet, its label and the top 3 SHAP factors."""
    scorer = _load(str(MODEL_PATH))
    if scorer is None:
        return None
    try:
        return scorer(features(readiness, facts, documents))
    except Exception as e:  # noqa: BLE001
        log.warning("Risk model scoring failed: %s", e)
        return None
