"""Stores provider reviews once, skipping duplicates by source id and content."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.ml.sentiment.preprocess import clean_review, content_hash
from app.models.sentiment import ExternalReview
from app.providers.metadata_normalizer import NormalizedReview


def ingest_reviews(db: Session, title_id: int, reviews: list[NormalizedReview]) -> int:
    if not reviews:
        return 0
    rows = db.scalars(select(ExternalReview).where(ExternalReview.title_id == title_id)).all()
    by_source = {(r.source, r.source_review_id): r for r in rows}
    hashes = {r.content_hash for r in rows}
    added = 0
    for review in reviews:
        cleaned = clean_review(review.content)
        if len(cleaned) < 3:
            continue
        digest = content_hash(cleaned)
        existing = by_source.get((review.source, review.review_id))
        if existing:
            existing.fetched_at = utcnow()
            if digest != existing.content_hash and digest not in hashes:
                hashes.add(digest)
                existing.content, existing.content_hash = cleaned, digest
            continue
        if digest in hashes:
            continue
        row = ExternalReview(
            title_id=title_id, source=review.source, source_review_id=review.review_id,
            author=review.author[:200], content=cleaned, url=review.url,
            author_rating=review.rating, content_hash=digest, published_at=review.published_at,
        )
        db.add(row)
        by_source[(review.source, review.review_id)] = row
        hashes.add(digest)
        added += 1
    db.flush()
    return added
