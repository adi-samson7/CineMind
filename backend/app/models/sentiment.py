from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UTCDateTime, utcnow
from app.models.metadata import title_fk


class ExternalReview(Base):
    __tablename__ = "external_reviews"
    __table_args__ = (
        UniqueConstraint("source", "source_review_id"),
        UniqueConstraint("title_id", "content_hash"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    source: Mapped[str] = mapped_column(String(30))
    source_review_id: Mapped[str] = mapped_column(String(120))
    author: Mapped[str] = mapped_column(String(200), default="")
    content: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(600))
    author_rating: Mapped[float | None] = mapped_column(Float)
    content_hash: Mapped[str] = mapped_column(String(64))
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SentimentModelVersion(Base):
    __tablename__ = "sentiment_model_versions"
    __table_args__ = (UniqueConstraint("name", "backend", "pipeline_version"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(150))
    backend: Mapped[str] = mapped_column(String(30))
    pipeline_version: Mapped[str] = mapped_column(String(20))
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class SentimentResult(Base):
    __tablename__ = "sentiment_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    external_review_id: Mapped[int | None] = mapped_column(
        ForeignKey("external_reviews.id", ondelete="CASCADE"), unique=True
    )
    user_review_id: Mapped[int | None] = mapped_column(
        ForeignKey("user_reviews.id", ondelete="CASCADE"), unique=True
    )
    model_version_id: Mapped[int] = mapped_column(
        ForeignKey("sentiment_model_versions.id", ondelete="CASCADE")
    )
    content_hash: Mapped[str] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(8))
    language_confidence: Mapped[float] = mapped_column(Float)
    label: Mapped[str | None] = mapped_column(String(14))
    score: Mapped[float | None] = mapped_column(Float)  # -1 (negative) .. 1 (positive)
    confidence: Mapped[float | None] = mapped_column(Float)
    is_uncertain: Mapped[bool] = mapped_column(default=False)
    uncertainty_reason: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    analyzed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    aspects: Mapped[list[SentimentAspect]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class SentimentAspect(Base):
    __tablename__ = "sentiment_aspects"

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(
        ForeignKey("sentiment_results.id", ondelete="CASCADE"), index=True
    )
    aspect: Mapped[str] = mapped_column(String(30), index=True)
    label: Mapped[str] = mapped_column(String(14))
    score: Mapped[float] = mapped_column(Float)
    mentions: Mapped[int] = mapped_column(Integer, default=1)
    snippet: Mapped[str] = mapped_column(String(400), default="")


class SentimentAggregate(Base):
    __tablename__ = "sentiment_aggregates"

    title_id: Mapped[int] = title_fk(primary_key=True)
    review_count: Mapped[int] = mapped_column(Integer, default=0)
    analyzed_count: Mapped[int] = mapped_column(Integer, default=0)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    signature: Mapped[str] = mapped_column(String(64), default="")
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
