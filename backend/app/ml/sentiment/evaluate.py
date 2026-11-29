"""Measured evaluation of sentiment classification and aspect analysis."""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    precision_recall_fscore_support,
)

from app.ml.sentiment.analyzer import POLARITY
from app.ml.sentiment.aspects import find_aspects
from app.ml.sentiment.classifier import LABELS
from app.ml.sentiment.preprocess import split_clauses


def _scores(truth, predicted, labels) -> dict:
    precision, recall, f1, _ = precision_recall_fscore_support(
        truth, predicted, labels=labels, average="macro", zero_division=0
    )
    return {
        "samples": len(truth),
        "accuracy": round(float(accuracy_score(truth, predicted)), 4),
        "macro_precision": round(float(precision), 4),
        "macro_recall": round(float(recall), 4),
        "macro_f1": round(float(f1), 4),
    }


def evaluate_classifier(classifier, examples: list[tuple[str, int]]) -> dict:
    """Five-class and polarity-only metrics on labelled sentences."""
    probabilities = classifier.predict([text for text, _ in examples])
    truth = np.array([label for _, label in examples])
    predicted = probabilities.argmax(axis=1)
    five = _scores(truth, predicted, list(range(5)))
    five["confusion_matrix"] = confusion_matrix(truth, predicted, labels=range(5)).tolist()
    five["labels"] = list(LABELS)
    five["within_one_class"] = round(float((np.abs(truth - predicted) <= 1).mean()), 4)
    # Polarity: ignore neutral truth, compare sign of expected sentiment.
    mask = truth != 2
    expected = probabilities @ POLARITY
    binary = _scores(truth[mask] > 2, expected[mask] > 0, [False, True])
    return {"five_class": five, "polarity": binary}


def polarity(score: float) -> str:
    return "positive" if score >= 0.2 else "negative" if score <= -0.2 else "neutral"


def evaluate_aspects(classifier, examples: list[dict]) -> dict:
    """Aspect extraction and aspect sentiment are measured separately."""
    true_positive = false_positive = false_negative = 0
    clauses, wanted = [], []
    for example in examples:
        gold = example["aspects"]
        found: dict[str, str] = {}
        for clause in split_clauses(example["text"]) or [example["text"]]:
            for aspect in find_aspects(clause):
                found.setdefault(aspect, clause)
        true_positive += len(set(found) & set(gold))
        false_positive += len(set(found) - set(gold))
        false_negative += len(set(gold) - set(found))
        for aspect in set(found) & set(gold):
            clauses.append(found[aspect])
            wanted.append(gold[aspect])
    precision = true_positive / max(true_positive + false_positive, 1)
    recall = true_positive / max(true_positive + false_negative, 1)
    extraction = {
        "sentences": len(examples),
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4),
    }
    scores = classifier.predict(clauses) @ POLARITY if clauses else []
    predicted = [polarity(s) for s in scores]
    classes = ["negative", "neutral", "positive"]
    sentiment = _scores(wanted, predicted, classes) if clauses else {"samples": 0}
    if clauses:
        sentiment["confusion_matrix"] = confusion_matrix(
            wanted, predicted, labels=classes
        ).tolist()
        sentiment["labels"] = classes
    return {"extraction": extraction, "sentiment": sentiment}
