from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, UTCDateTime, utcnow


def user_fk(**kwargs):
    return mapped_column(ForeignKey("users.id", ondelete="CASCADE"), **kwargs)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(80), nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    is_admin: Mapped[bool] = mapped_column(default=False, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    is_guest: Mapped[bool] = mapped_column(
        default=False, server_default=false(), nullable=False
    )

    profile: Mapped[UserProfile] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )
    preferences: Mapped[UserPreference] = relationship(
        uselist=False, cascade="all, delete-orphan", passive_deletes=True
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    user_agent: Mapped[str] = mapped_column(String(300), default="")


class PasswordResetToken(Base):
    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class UserProfile(Base, TimestampMixin):
    __tablename__ = "user_profiles"

    user_id: Mapped[int] = user_fk(primary_key=True)
    avatar_filename: Mapped[str | None] = mapped_column(String(120))
    bio: Mapped[str] = mapped_column(Text, default="")
    region: Mapped[str] = mapped_column(String(2), default="IN")
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship(back_populates="profile")


class UserPreference(Base, TimestampMixin):
    """Explicit preferences. Genre, language and country choices are normalised below."""

    __tablename__ = "user_preferences"

    user_id: Mapped[int] = user_fk(primary_key=True)
    content_type: Mapped[str] = mapped_column(String(8), default="both")
    runtime_preferences: Mapped[list] = mapped_column(JSON, default=list)
    series_preferences: Mapped[list] = mapped_column(JSON, default=list)
    eras: Mapped[list] = mapped_column(JSON, default=list)
    # Style question answers in [-1, 1], keyed by question id.
    style: Mapped[dict] = mapped_column(JSON, default=dict)
    # User corrections of inferred traits: {trait_id: "confirmed" | "rejected"}.
    trait_overrides: Mapped[dict] = mapped_column(JSON, default=dict)
    taste_description: Mapped[str] = mapped_column(Text, default="")


class UserGenrePreference(Base):
    __tablename__ = "user_genre_preferences"
    __table_args__ = (UniqueConstraint("user_id", "genre_slug"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    # Canonical slug so one choice applies to both movie and TV genre systems.
    genre_slug: Mapped[str] = mapped_column(String(40))
    media_type: Mapped[str] = mapped_column(String(8), default="both")
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class UserLanguagePreference(Base):
    __tablename__ = "user_language_preferences"
    __table_args__ = (UniqueConstraint("user_id", "language_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    language_code: Mapped[str] = mapped_column(String(8))
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class UserCountryPreference(Base):
    __tablename__ = "user_country_preferences"
    __table_args__ = (UniqueConstraint("user_id", "country_code"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    country_code: Mapped[str] = mapped_column(String(8))
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class OnboardingTitleChoice(Base):
    """Titles named as loved or disliked during onboarding."""

    __tablename__ = "user_onboarding_titles"
    __table_args__ = (UniqueConstraint("user_id", "title_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = user_fk(index=True)
    title_id: Mapped[int] = mapped_column(Integer, ForeignKey("titles.id", ondelete="CASCADE"))
    sentiment: Mapped[str] = mapped_column(String(8))  # "love" | "dislike"
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
