"""Reads the current interaction state of users from the database."""

from __future__ import annotations

from datetime import UTC, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ml.preference_learner import Interaction
from app.ml.user_profile_builder import ExplicitPreferences
from app.models import activity as a
from app.models import user as u
from app.models.metadata import Episode


def gather_interactions(
    db: Session, user_id: int | None = None
) -> dict[int, dict[int, Interaction]]:
    """``{user_id: {title_id: Interaction}}`` for one user or everyone."""
    result: dict[int, dict[int, Interaction]] = {}

    def item(uid: int, title_id: int) -> Interaction:
        return result.setdefault(uid, {}).setdefault(title_id, Interaction(title_id))

    def rows(model):
        statement = select(model)
        if user_id is not None:
            statement = statement.where(model.user_id == user_id)
        return db.scalars(statement.order_by(model.id))

    for row in rows(u.OnboardingTitleChoice):
        entry = item(row.user_id, row.title_id)
        entry.onboarding = row.sentiment
        entry.timestamps["onboarding"] = row.created_at
    for row in rows(a.UserRating):
        entry = item(row.user_id, row.title_id)
        entry.rating = row.rating
        entry.timestamps["rating"] = row.updated_at
    for row in rows(a.RecommendationFeedback):
        entry = item(row.user_id, row.title_id)
        if row.category == "reaction":
            entry.reaction = row.feedback_type
        elif row.category == "interest":
            entry.interest = row.feedback_type
        else:
            entry.steer, entry.steer_focus = row.feedback_type, list(row.focus or [])
        if row.explanation:
            entry.comments.append(row.explanation)
        entry.timestamps[row.category] = row.updated_at
    for row in rows(a.UserFavorite):
        entry = item(row.user_id, row.title_id)
        entry.favorite = True
        entry.timestamps["favorite"] = row.created_at
    for row in rows(a.UserWatchlistItem):
        entry = item(row.user_id, row.title_id)
        entry.watchlist = True
        entry.timestamps["watchlist"] = row.added_at
    for row in rows(a.UserTitleStatus):
        entry = item(row.user_id, row.title_id)
        entry.status = row.status
        entry.timestamps["status"] = row.updated_at
    for row in rows(a.UserWatchEvent):
        entry = item(row.user_id, row.title_id)
        entry.watch_count += 1
        when = datetime.combine(row.watched_on, time(12), tzinfo=UTC)
        when = min(when, row.created_at)
        current = entry.timestamps.get("watched")
        entry.timestamps["watched"] = max(current, when) if current else when
    for row in rows(a.UserReview):
        entry = item(row.user_id, row.title_id)
        entry.review = row.body
        entry.timestamps["review"] = row.updated_at

    progress = select(
        a.UserEpisodeProgress.user_id, a.UserEpisodeProgress.title_id, func.count()
    ).group_by(a.UserEpisodeProgress.user_id, a.UserEpisodeProgress.title_id)
    if user_id is not None:
        progress = progress.where(a.UserEpisodeProgress.user_id == user_id)
    watched = db.execute(progress).all()
    if watched:
        totals = dict(
            db.execute(
                select(Episode.title_id, func.count())
                .where(Episode.title_id.in_({t for _, t, _ in watched}),
                       Episode.season_number > 0)
                .group_by(Episode.title_id)
            ).all()
        )
        for uid, title_id, count in watched:
            if (uid, title_id) and title_id in result.get(uid, {}):
                result[uid][title_id].episode_fraction = min(
                    1.0, count / max(totals.get(title_id, 0), 1)
                )
    return result


def gather_explicit(db: Session, user_id: int) -> ExplicitPreferences:
    preference = db.get(u.UserPreference, user_id)

    def weights(model, key: str) -> dict[str, float]:
        return {
            getattr(row, key): row.weight
            for row in db.scalars(select(model).where(model.user_id == user_id))
        }

    explicit = ExplicitPreferences(
        genres=weights(u.UserGenrePreference, "genre_slug"),
        languages=weights(u.UserLanguagePreference, "language_code"),
        countries=weights(u.UserCountryPreference, "country_code"),
    )
    if preference:
        explicit.content_type = preference.content_type
        explicit.eras = list(preference.eras or [])
        explicit.runtimes = list(preference.runtime_preferences or [])
        explicit.series = list(preference.series_preferences or [])
        explicit.style = dict(preference.style or {})
        explicit.trait_overrides = dict(preference.trait_overrides or {})
        explicit.description = preference.taste_description or ""
    return explicit
