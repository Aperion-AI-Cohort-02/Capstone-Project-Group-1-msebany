"""Return-risk model: features, training, scoring."""

from __future__ import annotations

import builtins
import inspect
import json
from datetime import date
from pathlib import Path

import pytest

from priorauth.intake.oracle import oracle_intake
from priorauth.risk import features as feat
from priorauth.rules.engine import assess
from priorauth.schemas import RiskScore

CASE_001 = Path(__file__).resolve().parents[1] / "data" / "cases" / "case_001"
AS_OF = date(2026, 12, 1)


@pytest.fixture(scope="module")
def case_001():
    documents, facts = oracle_intake(CASE_001 / "documents")
    return assess(facts, documents, AS_OF), facts, documents


# -- features ---------------------------------------------------------------


def test_features_signature_uses_only_runtime_inputs():
    params = list(inspect.signature(feat.features).parameters)
    assert params == ["readiness", "facts", "documents"]


def test_features_are_deterministic_and_complete(case_001):
    readiness, facts, documents = case_001
    a = feat.features(readiness, facts, documents)
    b = feat.features(readiness, list(facts), list(documents))
    assert a == b
    assert list(a) == feat.FEATURES
    assert all(isinstance(v, float) for v in a.values())
    assert a["n_missing_documents"] == 0.0
    assert a["route_standard"] == 1.0
    assert a["therapy_days"] > 42


def test_features_read_no_files(case_001, monkeypatch):
    readiness, facts, documents = case_001

    def no_open(*args, **kwargs):
        raise AssertionError("features() must not read files")

    monkeypatch.setattr(builtins, "open", no_open)
    monkeypatch.setattr(Path, "read_text", no_open)
    monkeypatch.setattr(Path, "read_bytes", no_open)
    feat.features(readiness, facts, documents)


def test_features_see_missing_documents_and_scans(case_001):
    _, facts, documents = case_001
    docs = [
        d.model_copy(update={"is_scan": True}) if d.file == "therapy_record.pdf" else d
        for d in documents
        if d.file != "insurance_card.png"
    ]
    kept = [f for f in facts if f.source.file != "insurance_card.png"]
    r = assess(kept, docs, AS_OF)
    x = feat.features(r, kept, docs)
    assert x["n_missing_documents"] == 1.0
    assert x["n_scanned"] == 1.0
    assert x["n_unknown"] >= 1.0


# -- training ---------------------------------------------------------------


def _train_module():
    pytest.importorskip("pandas")  # train.py needs pandas and faker (data extra)
    pytest.importorskip("faker")
    from priorauth.risk import train

    return train


def test_seeds_never_include_eval_seed():
    train = _train_module()

    assert train.EVAL_SEED == 2026
    assert 2026 not in train.TRAIN_SEEDS
    assert train.TEST_SEED != 2026
    assert not set(train.TRAIN_SEEDS) & {train.TEST_SEED}
    with pytest.raises(ValueError):
        train.build_table(2026, 10)


def test_build_table_is_deterministic():
    train = _train_module()

    a, b = train.build_table(1, 30), train.build_table(1, 30)
    assert list(a.columns) == [*feat.FEATURES, "label", "label_clean", "route", "variant"]
    assert a.equals(b)
    assert set(a["label"]) <= {0, 1}


def test_training_small_run(tmp_path):
    pytest.importorskip("xgboost")
    pytest.importorskip("shap")
    train = _train_module()

    model_path, report_path = tmp_path / "risk.joblib", tmp_path / "risk.json"
    report = train.run(n_train=200, n_test=100, model_path=model_path, report_path=report_path)
    assert model_path.exists()
    saved = json.loads(report_path.read_text("utf-8"))
    assert saved == report
    assert set(report["models"]) == {"logistic_regression", "xgboost"}
    for m in report["models"].values():
        assert {"f1", "precision", "recall", "auc"} <= set(m["test"])
    assert report["rows"] == {"train": 200, "test": 100}
    assert 2026 not in report["seeds"]["train"] + [report["seeds"]["test"]]
    assert report["selected"] in report["models"]
    assert report["features"] == feat.FEATURES


# -- scoring ----------------------------------------------------------------


def test_score_case_001(case_001):
    pytest.importorskip("xgboost")
    pytest.importorskip("shap")
    from priorauth.risk import model

    if not model.MODEL_PATH.exists():
        pytest.skip("no trained model; run python -m priorauth.risk.train")
    readiness, facts, documents = case_001
    risk = model.score(readiness, facts, documents)
    assert isinstance(risk, RiskScore)
    assert 0 <= risk.probability <= 1
    assert risk.label == (
        "low" if risk.probability < 0.33 else "medium" if risk.probability < 0.66 else "high"
    )
    assert len(risk.top_factors) == 3
    assert all(f.feature in feat.FEATURES for f in risk.top_factors)
    mags = [abs(f.contribution) for f in risk.top_factors]
    assert mags == sorted(mags, reverse=True)
    assert risk.model_name
    assert model.score(readiness, facts, documents) == risk


def test_score_missing_model_returns_none(case_001, monkeypatch, tmp_path, caplog):
    from priorauth.risk import model

    monkeypatch.setattr(model, "MODEL_PATH", tmp_path / "nope.joblib")
    readiness, facts, documents = case_001
    assert model.score(readiness, facts, documents) is None
    assert "risk model" in caplog.text.lower()


def test_score_label_thresholds():
    from priorauth.risk.model import risk_label

    assert risk_label(0.0) == "low"
    assert risk_label(0.3299) == "low"
    assert risk_label(0.33) == "medium"
    assert risk_label(0.6599) == "medium"
    assert risk_label(0.66) == "high"
    assert risk_label(1.0) == "high"
