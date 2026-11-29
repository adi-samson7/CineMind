"""Taste analytics computed from actual activity, never estimated history."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.base import utcnow
from app.ml.catalog import get_catalog
from app.ml.evaluation import evaluate
from app.ml.hybrid_recommender import MIN_CALIBRATION_SAMPLES, fit_calibration
from app.ml.preference_learner import title_signal
from app.ml.traits import PRESENT, TRAIT_BY_ID, TRAITS
from app.ml.user_profile_builder import supported_traits, top_features
from app.models import activity as a
from app.models.metadata import Episode, Title
from app.models.ml import (
    ModelEvaluationResult,
    ModelVersion,
    PreferenceHistory,
    RecommendationResult,
)
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    COUNTRY_NAMES,
    LANGUAGE_NAMES,
)
from app.services import title_presenter
from app.services.recommendation_service import REJECTING, RecommendationService
from app.services.signals import gather_explicit, gather_interactions


class AnalyticsService:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id
        self.recommendations = RecommendationService(db, user_id)

    def _named(self, rows: list[dict], names: dict | None = None) -> list[dict]:
        return [
            row | {"label": (names or {}).get(row["key"], row["key"])} for row in rows
        ]

    def taste(self) -> dict:
        context = self.recommendations.context()
        catalog, profile = context.catalog, context.profile
        decades = {
            str(d): f"{d}s" for d in range(1870, 2040, 10)
        }

        def both(namespace, names=None, limit=8, min_titles=1):
            return {
                "liked": self._named(
                    top_features(profile, namespace, limit=limit, min_titles=min_titles), names
                ),
                "disliked": self._named(
                    top_features(profile, namespace, limit=limit, negative=True,
                                 min_titles=min_titles), names
                ),
            }

        traits = supported_traits(catalog, profile)
        referenced = [i for t in traits
                      for i in (*t["liked_title_ids"], *t["disliked_title_ids"])]
        names = {
            i: t.title for i, t in title_presenter.load_titles(self.db, referenced).items()
        }
        for trait in traits:
            trait["liked_titles"] = [names[i] for i in trait.pop("liked_title_ids") if i in names]
            trait["disliked_titles"] = [
                names[i] for i in trait.pop("disliked_title_ids") if i in names
            ]
        state = self.recommendations.context()
        from app.services import profile_state

        stored = profile_state.get_state(self.db, self.user_id)
        return {
            "summary": stored.summary,
            "updated_at": stored.computed_at,
            "maturity": round(state.profile.maturity, 3),
            "signals": profile.signal_count,
            "explicit_preferences": profile.explicit.count,
            "genres": both("genre", CANONICAL_GENRES),
            "languages": both("lang", LANGUAGE_NAMES),
            "countries": both("country", COUNTRY_NAMES),
            "decades": both("decade", decades),
            "actors": both("cast", min_titles=2),
            "directors": both("director"),
            "writers": both("writer", min_titles=2),
            "keywords": both("kw", limit=14),
            "runtime": both("runtime"),
            "series": both("series"),
            "certifications": both("cert"),
            "traits": traits,
            "available_traits": [{"id": t.id, "label": t.label} for t in TRAITS],
            "stats": self.stats(),
        }

    def stats(self) -> dict:
        uid = self.user_id

        def count(model, *conditions) -> int:
            return self.db.scalar(
                select(func.count()).select_from(model).where(model.user_id == uid, *conditions)
            )

        finished = self.db.execute(
            select(Title.id, Title.media_type, Title.runtime_minutes, a.UserTitleStatus.status)
            .join(a.UserTitleStatus, a.UserTitleStatus.title_id == Title.id)
            .where(a.UserTitleStatus.user_id == uid)
        ).all()
        movies = [r for r in finished
                  if r.media_type == "movie" and r.status in ("watched", "completed",
                                                              "rewatching")]
        series_done = [r for r in finished
                       if r.media_type == "tv" and r.status in ("watched", "completed")]
        series_started = [r for r in finished if r.media_type == "tv"]
        episode_minutes = self.db.execute(
            select(func.count(), func.sum(func.coalesce(Episode.runtime_minutes,
                                                        Title.runtime_minutes, 0)))
            .select_from(a.UserEpisodeProgress)
            .join(Episode, Episode.id == a.UserEpisodeProgress.episode_id)
            .join(Title, Title.id == a.UserEpisodeProgress.title_id)
            .where(a.UserEpisodeProgress.user_id == uid)
        ).one()
        ratings = list(
            self.db.scalars(select(a.UserRating.rating).where(a.UserRating.user_id == uid))
        )
        events = self.db.execute(
            select(a.UserWatchEvent.title_id, a.UserWatchEvent.watched_on)
            .where(a.UserWatchEvent.user_id == uid)
        ).all()
        monthly = Counter(f"{day:%Y-%m}" for _, day in events)
        rewatches = [(t, c) for t, c in Counter(t for t, _ in events).items() if c > 1]
        rewatches.sort(key=lambda r: -r[1])
        titles = title_presenter.load_titles(self.db, [t for t, _ in rewatches[:6]])
        movie_minutes = sum(r.runtime_minutes or 0 for r in movies)
        return {
            "movies_watched": len(movies),
            "series_completed": len(series_done),
            "series_tracked": len(series_started),
            "episodes_watched": episode_minutes[0],
            "minutes_watched": int(movie_minutes + (episode_minutes[1] or 0)),
            "ratings_count": len(ratings),
            "average_rating": round(sum(ratings) / len(ratings), 2) if ratings else None,
            "rating_distribution": [
                {"rating": step / 2, "count": ratings.count(step / 2)} for step in range(1, 11)
            ],
            "watchlist": count(a.UserWatchlistItem),
            "favorites": count(a.UserFavorite),
            "reviews": count(a.UserReview),
            "monthly_viewings": [
                {"month": month, "viewings": monthly[month]} for month in sorted(monthly)[-18:]
            ],
            "most_rewatched": [
                {"id": t, "title": titles[t].title, "times": c}
                for t, c in rewatches[:6] if t in titles
            ],
        }

    def evolution(self) -> dict:
        """Share of positive attention per genre and trait, per period of activity."""
        catalog = get_catalog(self.db)
        interactions = gather_interactions(self.db, self.user_id).get(self.user_id, {})
        dated = []
        now = utcnow()
        for title_id, interaction in interactions.items():
            signal = title_signal(interaction, now, 0)  # no recency decay in history
            if signal and signal.value > 0.2 and interaction.timestamps \
                    and title_id in catalog.index:
                dated.append((min(interaction.timestamps.values()), title_id, signal.value))
        dated.sort()
        history = self.db.scalars(
            select(PreferenceHistory)
            .where(PreferenceHistory.user_id == self.user_id)
            .order_by(PreferenceHistory.snapshot_at, PreferenceHistory.id)
        ).all()
        snapshots = [
            {
                "at": h.snapshot_at, "signals": h.interaction_count,
                "genres": {
                    CANONICAL_GENRES.get(k, k): v for k, v in h.snapshot["genres"].items()
                },
                "traits": {
                    TRAIT_BY_ID[k].label: v for k, v in h.snapshot["traits"].items()
                    if k in TRAIT_BY_ID
                },
            }
            for h in history[-60:]
        ]
        if not dated:
            return {"granularity": None, "periods": [], "snapshots": snapshots}
        span = (dated[-1][0] - dated[0][0]).days
        granularity = "year" if span > 540 else "quarter" if span > 150 else \
            "month" if span > 45 else "week" if span > 10 else "day"

        def period(when: datetime) -> str:
            when = when.astimezone(UTC)
            if granularity == "year":
                return str(when.year)
            if granularity == "quarter":
                return f"{when.year} Q{(when.month - 1) // 3 + 1}"
            if granularity == "month":
                return f"{when:%Y-%m}"
            if granularity == "week":
                iso = when.isocalendar()
                return f"{iso.year}-W{iso.week:02d}"
            return f"{when:%Y-%m-%d}"

        buckets: dict[str, dict] = defaultdict(
            lambda: {"genres": Counter(), "traits": Counter(), "weight": 0.0, "titles": 0}
        )
        for when, title_id, value in dated:
            bucket = buckets[period(when)]
            position = catalog.index[title_id]
            bucket["weight"] += value
            bucket["titles"] += 1
            for genre in catalog.items[position].genres:
                bucket["genres"][CANONICAL_GENRES.get(genre, genre)] += value
            for trait, score in catalog.trait_scores(position).items():
                if score >= PRESENT:
                    bucket["traits"][TRAIT_BY_ID[trait].label] += value
        periods = []
        for label, bucket in sorted(buckets.items()):
            total = bucket["weight"] or 1.0
            periods.append(
                {
                    "period": label, "titles": bucket["titles"],
                    "genres": {k: round(v / total, 3)
                               for k, v in bucket["genres"].most_common(8)},
                    "traits": {k: round(v / total, 3)
                               for k, v in bucket["traits"].most_common(8)},
                }
            )
        return {"granularity": granularity, "periods": periods, "snapshots": snapshots}

    def performance(self) -> dict:
        shown_rows = self.db.scalars(
            select(RecommendationResult).where(RecommendationResult.user_id == self.user_id)
        ).all()
        first: dict[int, RecommendationResult] = {}
        for row in sorted(shown_rows, key=lambda r: (r.first_shown_at, r.id)):
            first.setdefault(row.title_id, row)
        interactions = gather_interactions(self.db, self.user_id).get(self.user_id, {})
        outcomes: dict[int, str] = {}
        for title_id, row in first.items():
            interaction = interactions.get(title_id)
            if not interaction:
                continue
            after = {k for k, t in interaction.timestamps.items() if t > row.first_shown_at}
            if not after:
                continue
            negative = (
                ("reaction" in after and interaction.reaction == "disliked")
                or ("interest" in after and interaction.interest in REJECTING)
                or ("rating" in after and (interaction.rating or 5) <= 2)
                or ("steer" in after and interaction.steer == "less_like_this")
            )
            positive = (
                bool(after & {"watchlist", "favorite"})
                or ("reaction" in after and interaction.reaction in ("liked", "loved"))
                or ("rating" in after and (interaction.rating or 0) >= 3.5)
                or ("steer" in after and interaction.steer == "more_like_this")
                or ("status" in after and interaction.status in ("watching", "watched",
                                                                 "completed"))
            )
            outcomes[title_id] = "rejected" if negative else \
                "accepted" if positive else "other"

        def rate(ids) -> dict:
            ids = list(ids)
            accepted = sum(outcomes.get(i) == "accepted" for i in ids)
            rejected = sum(outcomes.get(i) == "rejected" for i in ids)
            return {
                "shown": len(ids), "accepted": accepted, "rejected": rejected,
                "acceptance_rate": round(accepted / len(ids), 4) if ids else None,
                "positive_share_of_responses":
                    round(accepted / (accepted + rejected), 4) if accepted + rejected else None,
            }

        catalog = get_catalog(self.db)
        sections: dict[str, list[int]] = defaultdict(list)
        for row in shown_rows:
            sections[row.section.split(":")[0]].append(row.title_id)
        gems = [
            t for t in first
            if t in catalog.index and catalog.popularity[catalog.index[t]] < 0.5
        ]
        feedback = dict(
            self.db.execute(
                select(a.RecommendationFeedback.feedback_type, func.count())
                .where(a.RecommendationFeedback.user_id == self.user_id)
                .group_by(a.RecommendationFeedback.feedback_type)
            ).all()
        )
        latest = self.db.scalar(
            select(ModelEvaluationResult)
            .where(ModelEvaluationResult.evaluation_type == "offline_ranking")
            .order_by(ModelEvaluationResult.id.desc()).limit(1)
        )
        calibration = self.db.scalar(
            select(ModelVersion)
            .where(ModelVersion.model_type == "calibration", ModelVersion.is_active.is_(True))
            .order_by(ModelVersion.id.desc())
        )
        context = self.recommendations.context()
        return {
            "overall": rate(first),
            "by_section": {k: rate(set(v)) for k, v in sections.items()},
            "exploration": rate(t for t, r in first.items() if r.is_exploration),
            "hidden_gems": rate(gems),
            "catalog_coverage": round(len(first) / max(len(catalog), 1), 4),
            "feedback": feedback,
            "model": {
                "weights": context.scored.weights,
                "configured_weights": get_settings().recommendation_weights,
                "collaborative_available": context.scored.collaborative.available,
                "collaborative_reason": context.scored.collaborative.reason,
                "embedding_model": catalog.embedder.name,
                "embedding_backend": catalog.embedder.kind,
                "catalog_size": len(catalog),
                "calibration": {
                    "fitted": calibration is not None,
                    "samples_available": len(
                        RecommendationService.calibration_samples(self.db)
                    ),
                    "samples_required": MIN_CALIBRATION_SAMPLES,
                },
            },
            "offline_evaluation": None if latest is None else {
                "created_at": latest.created_at, "dataset": latest.dataset,
                "k": latest.k, "metrics": latest.metrics,
            },
        }

    # -- system-wide jobs ----------------------------------------------------------

    @staticmethod
    def run_offline_evaluation(db: Session, k: int = 10) -> dict:
        settings = get_settings()
        catalog = get_catalog(db, force=True)
        users = {
            user: (interactions, gather_explicit(db, user))
            for user, interactions in gather_interactions(db).items()
        }
        report = evaluate(
            catalog, users, settings.recommendation_weights, k=k,
            min_users_cf=settings.cf_min_users, half_life=settings.recency_half_life_days,
        )
        db.add(
            ModelEvaluationResult(
                evaluation_type="offline_ranking", dataset="local interactions (time split)",
                k=k, metrics=report, details={},
            )
        )
        db.commit()
        return report

    @staticmethod
    def refit_calibration(db: Session) -> dict:
        samples = RecommendationService.calibration_samples(db)
        fitted = fit_calibration(samples)
        if fitted is None:
            return {"fitted": False, "samples": len(samples),
                    "required": MIN_CALIBRATION_SAMPLES}
        for row in db.scalars(
            select(ModelVersion).where(ModelVersion.model_type == "calibration")
        ):
            row.is_active = False
        slope, midpoint = fitted
        db.add(
            ModelVersion(
                model_type="calibration", name="logistic-match-calibration",
                signature=f"{len(samples)}", params={"slope": slope, "midpoint": midpoint},
                metrics={"samples": len(samples)},
            )
        )
        db.commit()
        return {"fitted": True, "samples": len(samples), "slope": slope, "midpoint": midpoint}
