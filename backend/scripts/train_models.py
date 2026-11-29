"""Prepare the machine-learning models.

    python scripts/train_models.py                 # everything
    python scripts/train_models.py --only sentiment-fallback
    python scripts/train_models.py --only download
    python scripts/train_models.py --only calibration
"""

from __future__ import annotations

import argparse

import joblib
from _common import settings
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import FeatureUnion, Pipeline

from app.ml.sentiment.classifier import SKLEARN_FILE, SklearnSentiment, TransformerSentiment
from app.ml.sentiment.datasets import load_sst5
from app.ml.sentiment.evaluate import evaluate_classifier


def train_sentiment_fallback() -> None:
    """TF-IDF + logistic regression on SST-5, used when transformers are unavailable."""
    train = load_sst5("train")
    pipeline = Pipeline(
        [
            ("features", FeatureUnion([
                ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
                ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3,
                                          sublinear_tf=True)),
            ])),
            ("model", LogisticRegression(C=1.0, max_iter=2000, class_weight="balanced")),
        ]
    )
    pipeline.fit([t for t, _ in train], [label for _, label in train])
    path = settings.models_dir / SKLEARN_FILE
    joblib.dump({"pipeline": pipeline, "name": "tfidf-logreg-sst5"}, path)
    metrics = evaluate_classifier(SklearnSentiment(path), load_sst5("test"))
    print(f"Fallback sentiment model saved to {path}")
    print(f"  SST-5 test: accuracy {metrics['five_class']['accuracy']:.3f}, "
          f"macro F1 {metrics['five_class']['macro_f1']:.3f}, "
          f"polarity accuracy {metrics['polarity']['accuracy']:.3f}")


def download_models() -> bool:
    """Fetch the transformer models once so the app can then run offline."""
    ok = True
    try:
        from app.ml.embeddings import TransformerEmbedder

        TransformerEmbedder(settings.embedding_model)
        print(f"Embedding model ready: {settings.embedding_model}")
        TransformerSentiment(settings.sentiment_model)
        print(f"Sentiment model ready: {settings.sentiment_model}")
    except Exception as exc:  # optional stack: report and continue
        print(f"Transformer models unavailable ({type(exc).__name__}: {exc}).")
        print("The app will use the LSA and scikit-learn fallbacks.")
        ok = False
    return ok


def calibrate() -> None:
    from app.database.session import session_scope
    from app.services.analytics_service import AnalyticsService

    with session_scope() as db:
        print("Match-score calibration:", AnalyticsService.refit_calibration(db))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("sentiment-fallback", "download", "calibration"))
    args = parser.parse_args()
    if args.only in (None, "sentiment-fallback"):
        train_sentiment_fallback()
    if args.only in (None, "download"):
        download_models()
    if args.only in (None, "calibration"):
        calibrate()


if __name__ == "__main__":
    main()
