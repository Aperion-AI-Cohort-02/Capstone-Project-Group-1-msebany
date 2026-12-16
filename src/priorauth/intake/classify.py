"""Document type from text alone: TF-IDF over words and word pairs + logistic regression.

Never looks at the file name. Trained by `python -m priorauth.intake.train_classifier` on
documents the generator renders from other seeds (never the evaluation seed, 2026).
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from priorauth.intake.text import DocText
from priorauth.schemas import DocumentType
from priorauth.tracing import doc_summary, traceable

MODEL_PATH = Path(__file__).parent / "models" / "doc_type.joblib"
MIN_PROBABILITY = 0.5


def prepare(text: str) -> str:
    """Lowercase, every digit -> 0, so dates and IDs don't become features of one case."""
    return re.sub(r"\d", "0", text.lower())


def train(texts: list[str], labels: list[DocumentType]):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline

    model = Pipeline(
        [
            (
                "tfidf",
                TfidfVectorizer(
                    ngram_range=(1, 2), min_df=2, preprocessor=prepare, sublinear_tf=True
                ),
            ),
            ("clf", LogisticRegression(max_iter=1000, alpha=0.1)),  # alpha = 1/C, i.e. C = 10
        ]
    )
    model.fit(texts, [DocumentType(x).value for x in labels])
    return model


@lru_cache(maxsize=1)
def _load():
    import joblib

    return joblib.load(MODEL_PATH)


@traceable(
    name="intake.classify_page",
    process_inputs=lambda i: doc_summary(i.get("doc")),
    process_outputs=lambda out: {"doc_type": out[0].value, "confidence": round(out[1], 4)},
)
def classify(doc: DocText, model=None) -> tuple[DocumentType, float]:
    text = doc.text
    if not text.strip():
        return DocumentType.OTHER, 0.0
    model = model or _load()
    if model.named_steps["tfidf"].transform([text]).nnz == 0:  # no known words at all
        return DocumentType.OTHER, 0.0
    probs = model.predict_proba([text])[0]
    i = int(probs.argmax())
    p = float(probs[i])
    if p < MIN_PROBABILITY:
        return DocumentType.OTHER, p
    return DocumentType(model.classes_[i]), p
