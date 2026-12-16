"""Score a prepared packet's return risk with the saved model and explain it with SHAP.

score() never raises: if the model file, xgboost or shap is unavailable, or scoring
fails, it logs a warning and returns None, so the pipeline runs without the ML extra.

Storage: risk.joblib holds the model name, feature order, SHAP background rows and the
library versions used for training. An XGBoost model is NOT pickled into it: pickles are
tied to the xgboost version that wrote them (loading under another version warns and may
break), so the booster is saved with XGBoost's own save_model as risk.ubj next to the
joblib file, a format every later xgboost reads. A logistic-regression pipeline is plain
sklearn and stays in the joblib file.
"""

from __future__ import annotations

import importlib.metadata
import logging
import platform
from functools import lru_cache
from pathlib import Path
from typing import Any

from priorauth.risk.features import features
from priorauth.schemas import CaseDocument, Fact, Readiness, RiskFactor, RiskScore
from priorauth.tracing import traceable

log = logging.getLogger(__name__)

MODEL_PATH = Path(__file__).resolve().parent / "models" / "risk.joblib"
TOP_FACTORS = 3
BOOSTER_SUFFIX = ".ubj"  # XGBoost's binary JSON (UBJSON) model format
VERSIONED_LIBRARIES = ("numpy", "pandas", "scikit-learn", "xgboost", "joblib")


def library_versions() -> dict[str, str | None]:
    """Python and library versions, recorded with the model and in reports/risk.json."""
    versions: dict[str, str | None] = {"python": platform.python_version()}
    for lib in VERSIONED_LIBRARIES:
        try:
            versions[lib] = importlib.metadata.version(lib)
        except importlib.metadata.PackageNotFoundError:
            versions[lib] = None
    return versions


def save_bundle(
    model: Any, model_name: str, feature_names: list[str], background: Any, path: Path
) -> None:
    """Write the model to path (joblib) and, for xgboost, the booster to path.ubj."""
    import joblib
    import numpy as np

    booster_path = path.with_suffix(BOOSTER_SUFFIX)
    path.parent.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model": model,
        "model_name": model_name,
        "features": list(feature_names),
        # A plain float array, not a DataFrame: a pickled DataFrame depends on the pandas
        # version and string backend (pyarrow) of the machine that trained it.
        "background": np.asarray(background, dtype=float),
        "versions": library_versions(),
        "booster_file": None,
    }
    if model_name == "xgboost":
        model.save_model(booster_path)
        bundle["model"], bundle["booster_file"] = None, booster_path.name
    else:
        booster_path.unlink(missing_ok=True)  # no stale booster from an earlier run
    joblib.dump(bundle, path, compress=3)


def load_bundle(path: Path) -> dict[str, Any]:
    """Read a bundle written by save_bundle; an xgboost model is rebuilt from its .ubj file."""
    import joblib
    import pandas as pd

    bundle = joblib.load(path)
    bundle["background"] = pd.DataFrame(bundle["background"], columns=bundle["features"])
    if bundle.get("booster_file"):
        from xgboost import XGBClassifier

        model = XGBClassifier()
        model.load_model(Path(path).parent / bundle["booster_file"])
        bundle["model"] = model
    return bundle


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
        return _Scorer(load_bundle(Path(path)))
    except ImportError as e:
        log.warning("Risk model unavailable (%s); install the 'ml' extra", e)
    except Exception as e:  # noqa: BLE001 - scoring is advisory and must not stop a run
        log.warning("Risk model could not be loaded from %s: %s", path, e)
    return None


def _trace_in(inputs: dict) -> dict:
    readiness = inputs.get("readiness")
    return {
        "route": readiness.route.value if readiness else None,
        "facts": len(inputs.get("facts") or []),
        "documents": len(inputs.get("documents") or []),
    }


def _trace_out(risk: RiskScore | None) -> dict:
    if risk is None:
        return {"risk": None}
    return {
        "probability": risk.probability,
        "label": risk.label,
        "model_name": risk.model_name,
        "top_factors": {f.feature: round(f.contribution, 4) for f in risk.top_factors},
    }


@traceable(name="risk.score", process_inputs=_trace_in, process_outputs=_trace_out)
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
