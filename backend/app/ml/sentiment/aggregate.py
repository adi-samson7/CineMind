"""Title-level summaries from analysed reviews."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer

from app.ml.sentiment.analyzer import label_from_score
from app.ml.sentiment.aspects import aspect_label
from app.ml.sentiment.classifier import LABELS

SMALL_SAMPLE = 5
_STOP = list(
    ENGLISH_STOP_WORDS
    | {"movie", "film", "films", "movies", "show", "series", "season", "episode", "just",
       "really", "like", "did", "does", "don", "didn", "isn", "wasn", "ve", "ll"}
)


def recurring_themes(documents: list[str], limit: int = 8) -> list[dict]:
    """Phrases and words used by several different reviewers."""
    if len(documents) < 3:
        return []
    vectorizer = CountVectorizer(
        stop_words=_STOP, ngram_range=(1, 2), binary=True, max_features=4000,
        min_df=max(2, len(documents) // 10), max_df=0.9 if len(documents) >= 20 else 1.0,
        token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z'-]{2,}\b",
    )
    try:
        matrix = vectorizer.fit_transform(documents)
    except ValueError:
        return []
    counts = np.asarray(matrix.sum(axis=0)).ravel()
    terms = vectorizer.get_feature_names_out()
    ranked = sorted(
        zip(terms, counts, strict=True),
        key=lambda tc: (tc[1] * (1.8 if " " in tc[0] else 1.0), tc[0]), reverse=True,
    )
    chosen: list[dict] = []
    for term, count in ranked:
        words = set(term.split())
        if any(words & set(c["term"].split()) for c in chosen):
            continue
        chosen.append({"term": str(term), "reviews": int(count)})
        if len(chosen) >= limit:
            break
    return chosen


def aggregate(reviews: list[dict]) -> dict:
    """``reviews`` items: label, score, uncertain, source, content, aspects, emotions,
    expectations, language."""
    # Uncertain readings count only when they come from English text the model supports.
    usable = [r for r in reviews if r["label"] and (not r["uncertain"] or r["language"] == "en")]
    total = len(usable)
    counts = Counter(r["label"] for r in usable)

    def share(*labels: str) -> float:
        return round(100 * sum(counts[x] for x in labels) / total, 1) if total else 0.0

    mean = float(np.mean([r["score"] for r in usable])) if total else None
    positive_pct = share("positive", "very_positive")
    negative_pct = share("negative", "very_negative")
    overall = None
    if total:
        overall = label_from_score(mean)
        if positive_pct >= 30 and negative_pct >= 30:
            overall = "mixed"

    grouped: dict[str, list[dict]] = defaultdict(list)
    for review in usable:
        for aspect in review["aspects"]:
            grouped[aspect["aspect"]].append(aspect | {"source": review["source"]})
    aspects = []
    for key, mentions in grouped.items():
        scores = np.array([m["score"] for m in mentions])
        positive = float((scores >= 0.2).mean())
        negative = float((scores <= -0.2).mean())
        value = float(scores.mean())
        label = "mixed" if positive >= 0.3 and negative >= 0.3 else label_from_score(value)
        ordered = sorted(mentions, key=lambda m: m["score"])
        aspects.append(
            {
                "aspect": key, "label_name": aspect_label(key), "label": label,
                "score": round(value, 3), "review_count": len(mentions),
                "positive_pct": round(100 * positive, 1),
                "negative_pct": round(100 * negative, 1),
                "best_snippet": ordered[-1]["snippet"] if ordered[-1]["score"] > 0.2 else None,
                "worst_snippet": ordered[0]["snippet"] if ordered[0]["score"] < -0.2 else None,
            }
        )
    aspects.sort(key=lambda a: a["review_count"], reverse=True)
    praised = sorted(
        (a for a in aspects if a["positive_pct"] >= 50),
        key=lambda a: a["review_count"] * a["positive_pct"], reverse=True,
    )[:4]
    criticised = sorted(
        (a for a in aspects if a["negative_pct"] >= 25),
        key=lambda a: a["review_count"] * a["negative_pct"], reverse=True,
    )[:4]
    english = [r for r in usable if r["language"] == "en"]
    emotions = Counter(e for r in english for e in r["emotions"])
    expectations = sorted(
        (e for r in english for e in r["expectations"]), key=lambda e: abs(e["score"]),
        reverse=True,
    )[:4]
    return {
        "total_reviews": len(reviews),
        "analyzed_reviews": total,
        "excluded_reviews": len(reviews) - total,
        "uncertain_reviews": sum(r["uncertain"] for r in reviews),
        "overall_label": overall,
        "mean_score": None if mean is None else round(mean, 3),
        "positive_pct": positive_pct,
        "mixed_pct": share("mixed"),
        "negative_pct": negative_pct,
        "distribution": {label: counts[label] for label in LABELS},
        "aspects": aspects,
        "most_praised": [a["label_name"] for a in praised],
        "most_criticized": [a["label_name"] for a in criticised],
        "praise_themes": recurring_themes(
            [r["content"] for r in english if r["score"] >= 0.2]
        ),
        "complaint_themes": recurring_themes(
            [r["content"] for r in english if r["score"] <= -0.2]
        ),
        "discussion_themes": recurring_themes([r["content"] for r in english]),
        "emotional_tone": [{"tone": t, "reviews": c} for t, c in emotions.most_common(5)],
        "expectations": expectations,
        "sources": dict(Counter(r["source"] for r in usable)),
        "languages": dict(Counter(r["language"] for r in reviews)),
        "small_sample": 0 < total < SMALL_SAMPLE,
    }
