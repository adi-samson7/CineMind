from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, UTCDateTime, utcnow
from app.models.metadata import title_fk
from app.models.user import user_fk


class UserTasteProfile(Base):
    __tablename__ = "user_taste_profiles"

    user_id: Mapped[int] = user_fk(primary_key=True)
    # Incremented on every meaningful interaction; recommendations cache on it.
    revision: Mapped[int] = mapped_column(Integer, default=1)
    computed_revision: Mapped[int] = mapped_column(Integer, default=0)
    profile: Mapped[dict] = mapped_column(JSON, default=dict)
    summary: Mapped[str] = mapped_column(Text, default="")
    interaction_count: Mapped[int] = mapped_column(Integer, default=0)
    computed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class UserPreferenceVector(Base):
    __tablename__ = "user_preference_vectors"
    __table_args__ = (UniqueConstraint("user_id", "kind"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    kind: Mapped[str] = mapped_column(String(30))
    model_name: Mapped[str] = mapped_column(String(150))
    dim: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class TitleEmbedding(Base):
    __tablename__ = "title_embeddings"
    __table_args__ = (UniqueConstraint("title_id", "model_name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    title_id: Mapped[int] = title_fk(index=True)
    model_name: Mapped[str] = mapped_column(String(150), index=True)
    dim: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)  # float32, L2-normalised
    text_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TitleTrait(Base):
    """Narrative/style trait scores in [0, 1] with the evidence that produced them."""

    __tablename__ = "title_traits"

    title_id: Mapped[int] = title_fk(primary_key=True)
    traits: Mapped[dict] = mapped_column(JSON, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    method: Mapped[str] = mapped_column(String(150))
    source_hash: Mapped[str] = mapped_column(String(64))
    computed_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_type: Mapped[str] = mapped_column(String(30), index=True)
    name: Mapped[str] = mapped_column(String(150))
    signature: Mapped[str] = mapped_column(String(64), index=True)
    params: Mapped[dict] = mapped_column(JSON, default=dict)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ModelEvaluationResult(Base):
    __tablename__ = "model_evaluation_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    model_version_id: Mapped[int | None] = mapped_column(
        ForeignKey("model_versions.id", ondelete="SET NULL")
    )
    evaluation_type: Mapped[str] = mapped_column(String(40), index=True)
    dataset: Mapped[str] = mapped_column(String(150))
    k: Mapped[int | None] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(JSON, default=dict)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class RecommendationResult(Base):
    __tablename__ = "recommendation_results"
    __table_args__ = (
        Index("ix_rec_results_user_section", "user_id", "section", "context_key"),
        UniqueConstraint("user_id", "section", "context_key", "title_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    section: Mapped[str] = mapped_column(String(60))
    # Date for daily picks, otherwise empty: one logged row per recommendation.
    context_key: Mapped[str] = mapped_column(String(20), default="")
    rank: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    match_score: Mapped[int | None] = mapped_column(Integer)
    components: Mapped[dict] = mapped_column(JSON, default=dict)
    is_exploration: Mapped[bool] = mapped_column(default=False)
    profile_revision: Mapped[int] = mapped_column(Integer, default=0)
    first_shown_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    explanations: Mapped[list[RecommendationExplanation]] = relationship(
        cascade="all, delete-orphan", passive_deletes=True
    )


class RecommendationExplanation(Base):
    __tablename__ = "recommendation_explanations"

    id: Mapped[int] = mapped_column(primary_key=True)
    result_id: Mapped[int] = mapped_column(
        ForeignKey("recommendation_results.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(String(500))
    evidence: Mapped[dict] = mapped_column(JSON, default=dict)
    weight: Mapped[float] = mapped_column(Float, default=0.0)


class PreferenceHistory(Base):
    __tablename__ = "preference_history"
    __table_args__ = (Index("ix_preference_history_user_time", "user_id", "snapshot_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    snapshot_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    trigger: Mapped[str] = mapped_column(String(40))
    interaction_count: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
