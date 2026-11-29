"""Evaluate sentiment models on public labelled data and the aspect validation set.

    python scripts/evaluate_sentiment.py                      # active model
    python scripts/evaluate_sentiment.py --backend sklearn
    python scripts/evaluate_sentiment.py --model <hugging face id>
"""

from __future__ import annotations

import argparse
import json

from _common import settings
from sqlalchemy import inspect, select

from app.database.session import get_engine, session_scope
from app.ml.sentiment.analyzer import PIPELINE_VERSION
from app.ml.sentiment.classifier import (
    SKLEARN_FILE,
    SklearnSentiment,
    TransformerSentiment,
    get_classifier,
)
from app.ml.sentiment.datasets import load_aspect_validation, load_sst5
from app.ml.sentiment.evaluate import evaluate_aspects, evaluate_classifier
from app.models.sentiment import SentimentModelVersion


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--backend", choices=("transformer", "sklearn"))
    parser.add_argument("--model", help="evaluate a specific transformer model")
    parser.add_argument("--limit", type=int, default=0, help="use only the first N test rows")
    parser.add_argument("--output", help="also write the report to this JSON file")
    parser.add_argument("--no-save", action="store_true", help="do not store the metrics")
    args = parser.parse_args()
    if args.model:
        classifier = TransformerSentiment(args.model)
    elif args.backend == "sklearn":
        classifier = SklearnSentiment(settings.models_dir / SKLEARN_FILE)
    elif args.backend == "transformer":
        classifier = TransformerSentiment(settings.sentiment_model)
    else:
        classifier = get_classifier()
    if classifier is None:
        print("No model available. Run scripts/train_models.py first.")
        return 1
    test = load_sst5("test")
    if args.limit:
        test = test[: args.limit]
    report = {
        "model": classifier.name,
        "backend": classifier.backend,
        "sst5_test": evaluate_classifier(classifier, test),
        "aspects": evaluate_aspects(classifier, load_aspect_validation()),
        "notes": "SST-5 is public movie-review data. The aspect set is a small "
                 "author-annotated sample and only indicative.",
    }
    print(json.dumps(report, indent=2))
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            json.dump(report, handle, indent=2)
    if not args.no_save and inspect(get_engine()).has_table("sentiment_model_versions"):
        with session_scope() as db:
            lookup = {"name": classifier.name, "backend": classifier.backend,
                      "pipeline_version": PIPELINE_VERSION}
            row = db.scalar(select(SentimentModelVersion).filter_by(**lookup))
            if row is None:
                row = SentimentModelVersion(**lookup)
                db.add(row)
            row.metrics = {"sst5_test": report["sst5_test"], "aspects": report["aspects"]}
        print("Metrics saved to the database.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
