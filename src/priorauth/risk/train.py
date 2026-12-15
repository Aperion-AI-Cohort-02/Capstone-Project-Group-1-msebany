"""Train the return-risk model: logistic regression (baseline) vs XGBoost.

    python -m priorauth.risk.train [--n-train 3000] [--n-test 1200]

Rows come from the generator's scenario recipes, without rendering documents or running
OCR. For each row we draw a recipe, build its gold-like case with scenarios.Draft, mark
~40% of non-PNG files as scanned or faxed (as build.choose_scans does), and simulate what
intake would hand the rules engine: one Fact per place a value is written, with some
facts dropped, digits misread and pages misclassified, more often on scans and faxes.
Then assess() gives the Readiness and features() the model inputs.

Seeds: rows for training come from TRAIN_SEEDS (1, 2), test rows from TEST_SEED (3).
The evaluation seed 2026 is never used.

The label (would the payer return this packet?) is a hidden rule over the true
scenario, LABEL_RULE below, plus LABEL_NOISE random flips. It is not the route.

Writes src/priorauth/risk/models/risk.joblib (plus risk.ubj, the XGBoost booster in
XGBoost's own format, when XGBoost is selected; see model.save_bundle) and
reports/risk.json, which records the library versions used.
"""

from __future__ import annotations

import argparse
import json
import random
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
from faker import Faker

from priorauth.generator.scenarios import (
    CARD,
    ELIG,
    FILE_TYPES,
    NOTE,
    PRIOR,
    PT,
    REF,
    Draft,
    Recipe,
    apply,
    recipes,
)
from priorauth.risk.features import FEATURES, features
from priorauth.risk.model import library_versions, save_bundle
from priorauth.rules.engine import assess
from priorauth.schemas import (
    EXPEDITED_RED_FLAGS,
    CaseDocument,
    DocumentType,
    Fact,
    RedFlag,
    SourceRef,
)

EVAL_SEED = 2026
TRAIN_SEEDS = (1, 2)
TEST_SEED = 3
LABEL_NOISE = 0.10
SCAN_SHARE = 0.40
ROOT = Path(__file__).resolve().parents[3]
MODEL_PATH = Path(__file__).resolve().parent / "models" / "risk.joblib"
REPORT_PATH = ROOT / "reports" / "risk.json"

LABEL_RULE = (
    "Hidden payer-return rule, applied to the TRUE scenario (not to intake output). "
    "Points: +2 if a document the policy requires is absent from the case; "
    "+2 if the clinical note and the therapy record disagree on therapy dates; "
    "+1 if conservative care is required (no red flag) and is not physical therapy or "
    "lasted under 8 weeks (56 days); "
    "+1 if the diagnosis code is non-specific (M54.50/M54.59); "
    "+1 if a prior lumbar MRI is within 12 months of the as-of date; "
    "+1 if two or more files are scanned or faxed (hard for the payer to read); "
    "+1 if the order is more than 14 days old on the as-of date; "
    "-1 if the red flag is cauda equina or a progressive neurologic deficit (clear urgency). "
    "Returned (label 1) if points >= 2. Then 10% of labels are flipped at random."
)

# Which documents state each fact (from the renderer's sources.json). Values that are None
# are not written, except prior_lumbar_mri_date, which the note always states.
WRITTEN_IN: dict[str, tuple[str, ...]] = {
    "member_id": (REF, CARD, ELIG),
    "member_name": (REF, NOTE, CARD, ELIG),
    "member_dob": (REF, NOTE),
    "plan_name": (REF, CARD, ELIG),
    "plan_type": (CARD, ELIG),
    "coverage_start": (CARD, ELIG),
    "coverage_end": (CARD, ELIG),
    "cpt_code": (REF, NOTE),
    "ordering_provider_name": (REF,),
    "ordering_provider_npi": (REF,),
    "order_signed": (REF,),
    "order_date": (REF,),
    "planned_service_date": (REF,),
    "icd10_codes": (REF, NOTE),
    "clinical_note_date": (NOTE,),
    "conservative_care_type": (NOTE, PT),
    "therapy_start_date": (NOTE, PT),
    "therapy_end_date": (NOTE, PT),
    "therapy_visit_count": (NOTE, PT),
    "symptoms_persist": (NOTE, PT),
    "red_flags": (NOTE,),
    "prior_lumbar_mri_date": (NOTE, PRIOR),
    "new_neuro_findings": (NOTE,),
    "surgery_planned": (NOTE,),
}
ALWAYS_WRITTEN = {"prior_lumbar_mri_date"}
DIGIT_FACTS = {"member_id", "ordering_provider_npi"}

# Simulated intake quality per file kind: (drop a fact, misread a digit, misclassify page,
# fact-confidence range, page-type-confidence range).
QUALITY = {
    "clean": (0.02, 0.00, 0.01, (0.90, 1.00), (0.85, 1.00)),
    "png": (0.08, 0.03, 0.02, (0.70, 0.95), (0.75, 1.00)),
    "scan": (0.10, 0.03, 0.05, (0.65, 0.95), (0.60, 0.95)),
    "fax": (0.20, 0.06, 0.10, (0.50, 0.90), (0.45, 0.90)),
}


@dataclass
class Row:
    x: dict[str, float]
    label: int
    label_clean: int
    route: str
    variant: str


def _check_seed(seed: int) -> None:
    if seed == EVAL_SEED:
        raise ValueError("seed 2026 builds the evaluation cases; never train or test on it")


def _misread(value: str, rng: random.Random) -> str:
    digits = [i for i, ch in enumerate(value) if ch.isdigit()]
    if not digits:
        return value
    i = rng.choice(digits)
    return value[:i] + str((int(value[i]) + rng.randint(1, 9)) % 10) + value[i + 1 :]


def simulate_intake(
    dr: Draft, rng: random.Random
) -> tuple[list[CaseDocument], list[Fact], dict[str, str]]:
    """What a realistic intake run would return for this draft, plus which files are scans."""
    kinds: dict[str, str] = {}
    for name in dr.files:
        if name.endswith(".png"):
            kinds[name] = "png"
        elif rng.random() < SCAN_SHARE:
            kinds[name] = rng.choice(["scan", "fax"])
        else:
            kinds[name] = "clean"
    # A scanned clinical note arrives as a PDF, as in build.choose_scans.
    served = {
        name: (name.removesuffix(".docx") + ".pdf" if kinds[name] in ("scan", "fax") else name)
        for name in dr.files
    }
    documents = []
    for name in dr.files:
        drop, _, misclass, _, (lo, hi) = QUALITY[kinds[name]]
        doc_type = DocumentType.OTHER if rng.random() < misclass else FILE_TYPES[name]
        documents.append(
            CaseDocument(
                file=served[name],
                doc_type=doc_type,
                doc_type_confidence=round(rng.uniform(lo, hi), 3),
                is_scan=kinds[name] in ("scan", "fax"),
            )
        )

    overrides = dr.details.get("note_overrides", {})
    facts = []
    for fact, files in WRITTEN_IN.items():
        value = dr.facts.get(fact)
        if value is None and fact not in ALWAYS_WRITTEN:
            continue
        for line, name in enumerate(files, 1):
            if name not in dr.files:
                continue
            if (
                fact == "therapy_visit_count"
                and name == NOTE
                and dr.facts["conservative_care_type"] == "home_exercise"
            ):
                continue
            if fact == "prior_lumbar_mri_date" and name == PRIOR and value is None:
                continue
            drop, misread, _, (lo, hi), _ = QUALITY[kinds[name]]
            if rng.random() < drop:
                continue
            v: Any = overrides.get(fact, value) if name == NOTE else value
            if fact in DIGIT_FACTS and isinstance(v, str) and rng.random() < misread:
                v = _misread(v, rng)
            facts.append(
                Fact(
                    name=fact,
                    value=v,
                    source=SourceRef(file=served[name], line=line),
                    confidence=round(rng.uniform(lo, hi), 3),
                )
            )
    return documents, facts, kinds


def payer_returns(dr: Draft, kinds: dict[str, str]) -> int:
    """LABEL_RULE, before noise. Reads the true scenario, never intake output."""
    f = dr.facts
    flags = {RedFlag(x) for x in f["red_flags"]}
    points = 0
    if dr.missing:
        points += 2
    if dr.details.get("note_overrides"):
        points += 2
    if not flags:
        care = f["conservative_care_type"]
        days = (
            (
                date.fromisoformat(f["therapy_end_date"])
                - date.fromisoformat(f["therapy_start_date"])
            ).days
            if f["therapy_start_date"] and f["therapy_end_date"]
            else 0
        )
        if care != "physical_therapy" or days < 56:
            points += 1
    if any(c in ("M54.50", "M54.59") for c in f["icd10_codes"]):
        points += 1
    prior = f["prior_lumbar_mri_date"]
    if prior and (dr.as_of - date.fromisoformat(prior)).days <= 365:
        points += 1
    if sum(k in ("scan", "fax") for k in kinds.values()) >= 2:
        points += 1
    if (dr.as_of - date.fromisoformat(f["order_date"])).days > 14:
        points += 1
    if flags & EXPEDITED_RED_FLAGS:
        points -= 1
    return int(points >= 2)


def make_row(recipe: Recipe, case_seed: int, fake: Faker) -> Row:
    rng = random.Random(case_seed)
    fake.seed_instance(case_seed)
    dr = Draft(f"sim_{case_seed}", rng, fake)
    apply(dr, recipe)
    documents, facts, kinds = simulate_intake(dr, rng)
    readiness = assess(facts, documents, dr.as_of)
    clean = payer_returns(dr, kinds)
    label = 1 - clean if rng.random() < LABEL_NOISE else clean
    return Row(
        features(readiness, facts, documents), label, clean, readiness.route.value, recipe.variant
    )


def build_table(seed: int, n: int) -> pd.DataFrame:
    """n rows drawn from the generator's recipes with this seed. Same seed, same table."""
    _check_seed(seed)
    pool = recipes()
    rng = random.Random(seed)
    fake = Faker("en_US")
    rows = []
    for i in range(n):
        rec = rng.choice(pool)
        row = make_row(rec, seed * 1_000_000 + i, fake)
        rows.append(
            {
                **row.x,
                "label": row.label,
                "label_clean": row.label_clean,
                "route": row.route,
                "variant": row.variant,
            }
        )
    return pd.DataFrame(rows, columns=[*FEATURES, "label", "label_clean", "route", "variant"])


def _split_rows(n: int, seeds: tuple[int, ...]) -> list[int]:
    base, extra = divmod(n, len(seeds))
    return [base + (i < extra) for i in range(len(seeds))]


def _models(seed: int) -> dict[str, Any]:
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from xgboost import XGBClassifier

    return {
        "logistic_regression": make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000)),
        "xgboost": XGBClassifier(
            n_estimators=300,
            max_depth=3,
            learning_rate=0.05,
            subsample=0.9,
            colsample_bytree=0.9,
            eval_metric="logloss",
            random_state=seed,
            n_jobs=1,
        ),
    }


def _metrics(y, proba) -> dict[str, float]:
    from sklearn.metrics import f1_score, precision_score, recall_score, roc_auc_score

    pred = (proba >= 0.5).astype(int)
    return {
        "f1": round(float(f1_score(y, pred, zero_division=0)), 4),
        "precision": round(float(precision_score(y, pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y, pred, zero_division=0)), 4),
        "auc": round(float(roc_auc_score(y, proba)), 4) if len(set(y)) > 1 else None,
    }


def run(
    n_train: int = 3000,
    n_test: int = 1200,
    model_path: Path = MODEL_PATH,
    report_path: Path = REPORT_PATH,
    train_seeds: tuple[int, ...] = TRAIN_SEEDS,
    test_seed: int = TEST_SEED,
) -> dict:
    """Build tables, fit both models, pick one by 5-fold CV F1 on train, save, report."""
    from sklearn.base import clone
    from sklearn.model_selection import StratifiedKFold, cross_val_score

    for s in (*train_seeds, test_seed):
        _check_seed(s)
    if test_seed in train_seeds:
        raise ValueError("test seed must differ from the training seeds")
    t0 = time.time()
    train = pd.concat(
        [
            build_table(s, k)
            for s, k in zip(train_seeds, _split_rows(n_train, train_seeds), strict=True)
        ],
        ignore_index=True,
    )
    test = build_table(test_seed, n_test)
    X, y = train[FEATURES], train["label"].to_numpy()
    Xt, yt = test[FEATURES], test["label"].to_numpy()

    report: dict[str, Any] = {"models": {}}
    fitted = {}
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=0)
    for name, model in _models(train_seeds[0]).items():
        cv_f1 = cross_val_score(clone(model), X, y, cv=cv, scoring="f1")
        model.fit(X, y)
        fitted[name] = model
        proba = model.predict_proba(Xt)[:, 1]
        report["models"][name] = {
            "cv_f1_train": round(float(cv_f1.mean()), 4),
            "test": _metrics(yt, proba),
            # Same predictions against the labels before noise: how well the rule is learned.
            "test_vs_clean_labels": _metrics(test["label_clean"].to_numpy(), proba),
        }
    selected = max(fitted, key=lambda m: report["models"][m]["cv_f1_train"])

    background = X.sample(min(200, len(X)), random_state=0).reset_index(drop=True)
    save_bundle(fitted[selected], selected, list(FEATURES), background, model_path)

    report.update(
        {
            "selected": selected,
            "selection": "higher mean 5-fold cross-validated F1 on the training rows",
            "threshold": 0.5,
            "rows": {"train": len(train), "test": len(test)},
            "seeds": {"train": list(train_seeds), "test": test_seed, "never": EVAL_SEED},
            "positive_rate": {
                "train": round(float(y.mean()), 4),
                "test": round(float(yt.mean()), 4),
            },
            "label_rule": LABEL_RULE,
            "label_noise": LABEL_NOISE,
            "features": list(FEATURES),
            "versions": library_versions(),
            "seconds": round(time.time() - t0, 1),
        }
    )
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n-train", type=int, default=3000)
    ap.add_argument("--n-test", type=int, default=1200)
    args = ap.parse_args(argv)
    report = run(args.n_train, args.n_test)
    for name, m in report["models"].items():
        t = m["test"]
        print(
            f"{name:20s} test F1 {t['f1']:.3f}  P {t['precision']:.3f}  "
            f"R {t['recall']:.3f}  AUC {t['auc']:.3f}  (CV F1 {m['cv_f1_train']:.3f})"
        )
    print(f"selected {report['selected']}; {report['rows']} rows in {report['seconds']} s")
    print(f"wrote {MODEL_PATH} ({MODEL_PATH.stat().st_size // 1024} KB) and {REPORT_PATH}")


if __name__ == "__main__":
    main()
