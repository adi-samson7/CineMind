"""Review-level and aspect-level analysis built on a sentence classifier."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.ml.sentiment.aspects import EXPECTATION, find_aspects, find_emotions
from app.ml.sentiment.classifier import LABELS
from app.ml.sentiment.preprocess import detect_language, split_clauses, split_sentences

PIPELINE_VERSION = "1"
POLARITY = np.array([-1.0, -0.5, 0.0, 0.5, 1.0])
MIN_LANGUAGE_CONFIDENCE = 0.6
MAX_SENTENCES = 60


@dataclass
class AspectResult:
    aspect: str
    label: str
    score: float
    mentions: int
    snippet: str


@dataclass
class ReviewAnalysis:
    language: str
    language_confidence: float
    label: str | None = None
    score: float | None = None
    confidence: float | None = None
    uncertain: bool = False
    reason: str | None = None
    probabilities: dict[str, float] = field(default_factory=dict)
    aspects: list[AspectResult] = field(default_factory=list)
    emotions: list[str] = field(default_factory=list)
    expectations: list[dict] = field(default_factory=list)
    sentence_count: int = 0


def label_from_score(score: float) -> str:
    if score >= 0.6:
        return "very_positive"
    if score >= 0.2:
        return "positive"
    if score > -0.2:
        return "mixed"
    if score > -0.6:
        return "negative"
    return "very_negative"


def combine(probabilities: np.ndarray, lengths: list[int]) -> tuple[str, float, float, np.ndarray]:
    """Aggregate sentence probabilities into (label, score, confidence, distribution)."""
    scores = probabilities @ POLARITY
    weights = (0.3 + np.abs(scores)) * np.sqrt(np.clip(lengths, 20, 300))
    weights = weights / weights.sum()
    distribution = weights @ probabilities
    score = float(weights @ scores)
    if len(scores) == 1:
        label = LABELS[int(np.argmax(probabilities[0]))]
    else:
        praise = float(weights[scores > 0.25].sum())
        complaint = float(weights[scores < -0.25].sum())
        if praise >= 0.28 and complaint >= 0.28 and abs(score) < 0.4:
            label = "mixed"
        else:
            label = label_from_score(score)
    return label, score, float(distribution.max()), distribution


def analyze_many(texts: list[str], classifier) -> list[ReviewAnalysis]:
    """Analyse reviews with one batched model call for all sentences and clauses."""
    analyses: list[ReviewAnalysis] = []
    units: list[str] = []
    index: dict[str, int] = {}

    def unit(text: str) -> int:
        if text not in index:
            index[text] = len(units)
            units.append(text)
        return index[text]

    plans = []
    for text in texts:
        language, confidence = detect_language(text)
        analysis = ReviewAnalysis(language, round(confidence, 3))
        analyses.append(analysis)
        if language == "und":
            analysis.uncertain, analysis.reason = True, "Language could not be identified."
            plans.append(None)
            continue
        if language not in classifier.languages and confidence >= MIN_LANGUAGE_CONFIDENCE:
            analysis.uncertain = True
            analysis.reason = f"The active model does not support language '{language}'."
            plans.append(None)
            continue
        if confidence < MIN_LANGUAGE_CONFIDENCE:
            analysis.uncertain, analysis.reason = True, "Language confidence is low."
        elif language != "en":
            analysis.uncertain = True
            analysis.reason = f"Model accuracy is not validated for language '{language}'."
        sentences = split_sentences(text)[:MAX_SENTENCES] or [text[:600]]
        clauses = []
        if language == "en":  # aspect terms are English only
            for sentence in sentences:
                parts = split_clauses(sentence) or [sentence]
                for clause in parts:
                    found = find_aspects(clause)
                    if found:
                        clauses.append((unit(clause), found, clause))
                if EXPECTATION.search(sentence):
                    analysis.expectations.append(
                        {"text": sentence[:300], "unit": unit(sentence)}
                    )
            analysis.emotions = sorted({e for s in sentences for e in find_emotions(s)})
        plans.append(([unit(s) for s in sentences], sentences, clauses))

    probabilities = classifier.predict(units)

    for analysis, plan in zip(analyses, plans, strict=True):
        if plan is None:
            continue
        sentence_units, sentences, clauses = plan
        label, score, confidence, distribution = combine(
            probabilities[sentence_units], [len(s) for s in sentences]
        )
        analysis.label, analysis.score = label, round(score, 4)
        analysis.confidence = round(confidence, 4)
        analysis.sentence_count = len(sentences)
        analysis.probabilities = {
            name: round(float(p), 4) for name, p in zip(LABELS, distribution, strict=True)
        }
        if confidence < 0.35 and not analysis.uncertain:
            analysis.uncertain, analysis.reason = True, "The model is unsure about this text."
        grouped: dict[str, list[tuple[float, str]]] = {}
        for position, found, clause in clauses:
            value = float(probabilities[position] @ POLARITY)
            for aspect in found:
                grouped.setdefault(aspect, []).append((value, clause))
        for aspect, mentions in grouped.items():
            mean = float(np.mean([m[0] for m in mentions]))
            snippet = max(mentions, key=lambda m: abs(m[0]))[1]
            analysis.aspects.append(
                AspectResult(aspect, label_from_score(mean), round(mean, 4), len(mentions),
                             snippet[:400])
            )
        for entry in analysis.expectations:
            entry["score"] = round(float(probabilities[entry.pop("unit")] @ POLARITY), 3)
    return analyses
