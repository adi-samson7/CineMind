from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UTCDateTime, utcnow
from app.models.metadata import title_fk
from app.models.user import user_fk

VIEWING_STATUSES = ("watching", "watched", "completed", "on_hold", "dropped", "rewatching")
FEEDBACK_CATEGORIES: dict[str, tuple[str, ...]] = {
    "reaction": ("loved", "liked", "okay", "disliked"),
    "interest": ("not_interested", "hidden"),
    "steer": ("more_like_this", "less_like_this"),
}


class UserRating(Base, TimestampMixin):
    __tablename__ = "user_ratings"
    __table_args__ = (
        UniqueConstraint("user_id", "title_id"),
        CheckConstraint("rating >= 0.5 AND rating <= 5", name="rating_range"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    rating: Mapped[float] = mapped_column(Float)


class UserReview(Base, TimestampMixin):
    __tablename__ = "user_reviews"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    body: Mapped[str] = mapped_column(Text)
    is_public: Mapped[bool] = mapped_column(default=False)
    contains_spoilers: Mapped[bool] = mapped_column(default=False)


class UserWatchlistItem(Base):
    """Titles the user wants to watch. Presence of a row is the signal."""

    __tablename__ = "user_watchlist"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    priority: Mapped[int] = mapped_column(Integer, default=0)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserWatchEvent(Base):
    """One viewing of a title on a date; two or more events mean a rewatch."""

    __tablename__ = "user_watch_history"
    __table_args__ = (
        UniqueConstraint("user_id", "title_id", "watched_on"),
        Index("ix_watch_history_user_date", "user_id", "watched_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    watched_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserTitleStatus(Base):
    __tablename__ = "user_title_status"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    status: Mapped[str] = mapped_column(String(12))
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)


class UserEpisodeProgress(Base):
    __tablename__ = "user_episode_progress"
    __table_args__ = (UniqueConstraint("user_id", "episode_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    episode_id: Mapped[int] = mapped_column(
        ForeignKey("episodes.id", ondelete="CASCADE"), index=True
    )
    watched_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserFavorite(Base):
    __tablename__ = "user_favorites"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserCustomList(Base, TimestampMixin):
    __tablename__ = "user_custom_lists"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(500), default="")

    items: Mapped[list[UserCustomListItem]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="UserCustomListItem.position",
    )


class UserCustomListItem(Base):
    __tablename__ = "user_custom_list_items"
    __table_args__ = (UniqueConstraint("list_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    list_id: Mapped[int] = mapped_column(
        ForeignKey("user_custom_lists.id", ondelete="CASCADE"), index=True
    )
    title_id: Mapped[int] = title_fk(index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class UserNote(Base, TimestampMixin):
    __tablename__ = "user_notes"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    body: Mapped[str] = mapped_column(Text)


class RecommendationFeedback(Base, TimestampMixin):
    """Current feedback state: at most one row per (user, title, category)."""

    __tablename__ = "recommendation_feedback"
    __table_args__ = (UniqueConstraint("user_id", "title_id", "category"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = title_fk(index=True)
    category: Mapped[str] = mapped_column(String(10))
    feedback_type: Mapped[str] = mapped_column(String(20))
    explanation: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(40), default="")
    # Characteristics (feature keys) the user singled out for more/less of.
    focus: Mapped[list] = mapped_column(JSON, default=list)
