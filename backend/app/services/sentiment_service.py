"""Analyses stored reviews once per model version and caches title summaries."""

from __future__ import annotations

import hashlib
import threading

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.ml.sentiment.aggregate import aggregate
from app.ml.sentiment.analyzer import PIPELINE_VERSION, ReviewAnalysis, analyze_many
from app.ml.sentiment.classifier import get_classifier
from app.ml.sentiment.preprocess import clean_review, content_hash
from app.models.activity import UserReview
from app.models.sentiment import (
    ExternalReview,
    SentimentAggregate,
    SentimentAspect,
    SentimentModelVersion,
    SentimentResult,
)
from app.models.user import User

_lock = threading.Lock()


class SentimentService:
    def __init__(self, db: Session):
        self.db = db

    def _model_version(self, classifier) -> SentimentModelVersion:
        lookup = {"name": classifier.name, "backend": classifier.backend,
                  "pipeline_version": PIPELINE_VERSION}
        row = self.db.scalar(select(SentimentModelVersion).filter_by(**lookup))
        if row is None:
            row = SentimentModelVersion(**lookup, metrics={})
            self.db.add(row)
            self.db.flush()
        return row

    def _store(self, result: SentimentResult, analysis: ReviewAnalysis) -> None:
        result.language = analysis.language
        result.language_confidence = analysis.language_confidence
        result.label, result.score = analysis.label, analysis.score
        result.confidence = analysis.confidence
        result.is_uncertain = analysis.uncertain
        result.uncertainty_reason = analysis.reason
        result.details = {
            "probabilities": analysis.probabilities, "emotions": analysis.emotions,
            "expectations": analysis.expectations, "sentences": analysis.sentence_count,
        }
        result.analyzed_at = utcnow()
        result.aspects = [
            SentimentAspect(aspect=a.aspect, label=a.label, score=a.score,
                            mentions=a.mentions, snippet=a.snippet)
            for a in analysis.aspects
        ]

    def _sources(self, title_id: int):
        external = self.db.scalars(
            select(ExternalReview).where(ExternalReview.title_id == title_id)
            .order_by(ExternalReview.published_at.desc().nulls_last(), ExternalReview.id)
        ).all()
        own = self.db.execute(
            select(UserReview, User.display_name)
            .join(User, User.id == UserReview.user_id)
            .where(UserReview.title_id == title_id)
        ).all()
        return external, own

    def analyze_title(self, title_id: int, *, force: bool = False) -> dict:
        """Analyse anything new, then return the stored summary."""
        self.db.commit()
        external, own = self._sources(title_id)
        classifier = get_classifier()
        if classifier is None:
            return {"status": "unavailable", "reason": (
                "No sentiment model is available. Install the ML requirements or run "
                "scripts/train_models.py."), "review_count": len(external) + len(own)}
        with _lock:
            version = self._model_version(classifier)
            # Inference can take seconds: never hold the database write lock during it.
            self.db.commit()
            existing = self.db.scalars(
                select(SentimentResult).where(SentimentResult.title_id == title_id)
            ).all()
            by_external = {r.external_review_id: r for r in existing if r.external_review_id}
            by_user = {r.user_review_id: r for r in existing if r.user_review_id}
            pending = []
            for review in external:
                current = by_external.get(review.id)
                if (force or current is None or current.content_hash != review.content_hash
                        or current.model_version_id != version.id):
                    pending.append((current, "external_review_id", review.id, review.content,
                                    review.content_hash))
            for review, _name in own:
                text = clean_review(review.body)
                digest = content_hash(text)
                current = by_user.get(review.id)
                if (force or current is None or current.content_hash != digest
                        or current.model_version_id != version.id):
                    pending.append((current, "user_review_id", review.id, text, digest))
            if pending:
                analyses = analyze_many([p[3] for p in pending], classifier)
                for (current, column, ident, _text, digest), analysis in zip(
                    pending, analyses, strict=True
                ):
                    result = current or SentimentResult(title_id=title_id, **{column: ident})
                    result.model_version_id, result.content_hash = version.id, digest
                    self._store(result, analysis)
                    self.db.add(result)
                self.db.flush()
            summary = self._summarise(title_id, external, own, version)
            self.db.commit()
        return summary

    def _summarise(self, title_id, external, own, version) -> dict:
        results = self.db.scalars(
            select(SentimentResult).where(SentimentResult.title_id == title_id)
        ).all()
        by_external = {r.external_review_id: r for r in results if r.external_review_id}
        by_user = {r.user_review_id: r for r in results if r.user_review_id}
        # Private in-app reviews never contribute to the shared summary.
        public = [(by_external.get(r.id), r.source, r.content) for r in external]
        public += [(by_user.get(r.id), "cinemind", r.body) for r, _ in own if r.is_public]
        public = [(res, src, text) for res, src, text in public if res is not None]
        signature = hashlib.sha256(
            "|".join(
                sorted(f"{r.id}:{r.content_hash}:{r.model_version_id}" for r, _, _ in public)
            ).encode()
        ).hexdigest()
        row = self.db.get(SentimentAggregate, title_id)
        if row is None or row.signature != signature:
            data = aggregate(
                [
                    {
                        "label": r.label, "score": r.score, "uncertain": r.is_uncertain,
                        "language": r.language, "source": source, "content": text,
                        "aspects": [
                            {"aspect": a.aspect, "score": a.score, "snippet": a.snippet}
                            for a in r.aspects
                        ],
                        "emotions": r.details.get("emotions", []),
                        "expectations": r.details.get("expectations", []),
                    }
                    for r, source, text in public
                ]
            )
            if row is None:
                row = SentimentAggregate(title_id=title_id)
                self.db.add(row)
            row.data, row.signature, row.computed_at = data, signature, utcnow()
            row.review_count = len(external) + sum(r.is_public for r, _ in own)
            row.analyzed_count = data["analyzed_reviews"]
        return {
            "status": "ok" if row.data["analyzed_reviews"] else "no_reviews",
            **row.data,
            "computed_at": row.computed_at,
            "model": {"name": version.name, "backend": version.backend,
                      "metrics": version.metrics},
        }

    def reviews(self, title_id: int, viewer_id: int, limit: int = 40) -> list[dict]:
        """Provider and in-app reviews with their analysis; private ones only to authors."""
        external, own = self._sources(title_id)
        results = self.db.scalars(
            select(SentimentResult).where(SentimentResult.title_id == title_id)
        ).all()
        by_external = {r.external_review_id: r for r in results if r.external_review_id}
        by_user = {r.user_review_id: r for r in results if r.user_review_id}

        def sentiment(result):
            if result is None:
                return None
            return {"label": result.label, "score": result.score,
                    "confidence": result.confidence, "uncertain": result.is_uncertain,
                    "reason": result.uncertainty_reason, "language": result.language}

        out = [
            {
                "id": f"user-{review.id}", "source": "cinemind", "author": name,
                "content": review.body, "is_own": review.user_id == viewer_id,
                "is_public": review.is_public,
                "contains_spoilers": review.contains_spoilers, "url": None, "rating": None,
                "published_at": review.updated_at,
                "sentiment": sentiment(by_user.get(review.id)),
            }
            for review, name in own
            if review.is_public or review.user_id == viewer_id
        ]
        out.sort(key=lambda r: not r["is_own"])
        out += [
            {
                "id": f"external-{review.id}", "source": review.source,
                "author": review.author, "content": review.content, "is_own": False,
                "is_public": True, "contains_spoilers": False, "url": review.url,
                "rating": review.author_rating, "published_at": review.published_at,
                "sentiment": sentiment(by_external.get(review.id)),
            }
            for review in external
        ]
        return out[:limit]

    def stored_summary(self, title_id: int) -> dict | None:
        row = self.db.get(SentimentAggregate, title_id)
        if row is None or not row.analyzed_count:
            return None
        return {
            key: row.data.get(key)
            for key in ("analyzed_reviews", "overall_label", "mean_score", "positive_pct",
                        "mixed_pct", "negative_pct", "distribution", "most_praised",
                        "most_criticized", "small_sample")
        }
