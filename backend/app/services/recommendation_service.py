"""Builds a user's profile, scores the catalogue and assembles recommendation sections."""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.database.base import utcnow
from app.ml.catalog import Catalog, get_catalog
from app.ml.collaborative import CollaborativeModel, CollaborativeResult
from app.ml.collections import build_collections
from app.ml.content_based import shared_characteristics, similar_titles
from app.ml.diversity import diversify, recommend_list
from app.ml.explanations import explain, feature_label
from app.ml.hybrid_recommender import DEFAULT_CALIBRATION, HybridRecommender, Scored
from app.ml.personality import describe_taste
from app.ml.preference_learner import title_signal
from app.ml.traits import PRESENT, TRAIT_BY_ID
from app.ml.user_profile_builder import (
    UserProfile,
    build_profile,
    supported_traits,
    top_features,
)
from app.models.activity import RecommendationFeedback, UserRating
from app.models.metadata import TitleListEntry
from app.models.ml import (
    ModelVersion,
    PreferenceHistory,
    RecommendationExplanation,
    RecommendationResult,
    UserPreferenceVector,
    UserTasteProfile,
)
from app.services import profile_state, title_presenter
from app.services.signals import gather_explicit, gather_interactions

REJECTING = ("disliked", "not_interested", "hidden")
SNAPSHOT_COALESCE = timedelta(minutes=10)


@dataclass
class Context:
    catalog: Catalog
    profile: UserProfile
    scored: Scored
    revision: int


_cache: dict[int, tuple[tuple, Context]] = {}
_cf_cache: tuple[tuple, CollaborativeModel] | None = None
_lock = threading.RLock()
_log_lock = threading.Lock()


def clear_caches() -> None:
    global _cf_cache
    with _lock:
        _cache.clear()
        _cf_cache = None


def active_calibration(db: Session) -> tuple[float, float]:
    row = db.scalar(
        select(ModelVersion)
        .where(ModelVersion.model_type == "calibration", ModelVersion.is_active.is_(True))
        .order_by(ModelVersion.id.desc())
    )
    if row:
        return row.params["slope"], row.params["midpoint"]
    return DEFAULT_CALIBRATION


class RecommendationService:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id
        self._context: Context | None = None

    # -- context -----------------------------------------------------------------

    def _collaborative(self) -> CollaborativeResult:
        global _cf_cache
        signature = tuple(
            self.db.execute(
                select(func.count(), func.sum(UserTasteProfile.revision))
            ).one()
        )
        if _cf_cache is None or _cf_cache[0] != signature:
            settings = get_settings()
            now = utcnow()
            signals: dict[int, dict[int, float]] = {}
            for user, interactions in gather_interactions(self.db).items():
                for title_id, interaction in interactions.items():
                    signal = title_signal(interaction, now, settings.recency_half_life_days)
                    if signal:
                        signals.setdefault(user, {})[title_id] = signal.weight
            _cf_cache = (
                signature, CollaborativeModel(signals, min_users=settings.cf_min_users)
            )
        return _cf_cache[1].predict(self.user_id)

    def context(self, *, require: int | None = None) -> Context:
        if self._context and (require is None or require in self._context.catalog.index):
            return self._context
        settings = get_settings()
        catalog = get_catalog(self.db, require=require)
        state = profile_state.get_state(self.db, self.user_id)
        calibration = active_calibration(self.db)
        others = self.db.scalar(select(func.sum(UserTasteProfile.revision)))
        key = (state.revision, id(catalog), calibration, others, date.today())
        with _lock:
            cached = _cache.get(self.user_id)
            if cached and cached[0] == key:
                self._context = cached[1]
                return cached[1]
        interactions = gather_interactions(self.db, self.user_id).get(self.user_id, {})
        profile = build_profile(
            catalog, interactions, gather_explicit(self.db, self.user_id), utcnow(),
            settings.recency_half_life_days,
        )
        recommender = HybridRecommender(settings.recommendation_weights, calibration)
        scored = recommender.score(catalog, profile, self._collaborative())
        context = Context(catalog, profile, scored, state.revision)
        if state.computed_revision != state.revision:
            self._persist_profile(state, context)
        with _lock:
            _cache[self.user_id] = (key, context)
            while len(_cache) > 50:
                _cache.pop(next(iter(_cache)))
        self._context = context
        return context

    def _persist_profile(self, state: UserTasteProfile, context: Context) -> None:
        catalog, profile = context.catalog, context.profile
        traits = supported_traits(catalog, profile)
        snapshot = {
            "genres": {g["key"]: g["affinity"] for g in top_features(profile, "genre", limit=12)},
            "disliked_genres": {
                g["key"]: g["affinity"]
                for g in top_features(profile, "genre", limit=8, negative=True)
            },
            "traits": {
                t["id"]: t["strength"] * (1 if t["direction"] == "likes" else -1)
                for t in traits if t["direction"] != "none"
            },
            "languages": {g["key"]: g["affinity"] for g in top_features(profile, "lang")},
        }
        state.profile = snapshot | {
            "maturity": round(profile.maturity, 3),
            "directors": top_features(profile, "director", limit=8),
            "actors": top_features(profile, "cast", limit=8),
            "writers": top_features(profile, "writer", limit=8),
            "positive_keywords": top_features(profile, "kw", limit=15),
            "negative_keywords": top_features(profile, "kw", limit=15, negative=True),
        }
        state.summary = describe_taste(catalog, profile)
        state.interaction_count = profile.signal_count
        state.computed_revision = state.revision
        state.computed_at = utcnow()
        self._persist_vectors(context)
        if profile.has_evidence:
            last = self.db.scalar(
                select(PreferenceHistory)
                .where(PreferenceHistory.user_id == self.user_id)
                .order_by(PreferenceHistory.snapshot_at.desc(), PreferenceHistory.id.desc())
                .limit(1)
            )
            if last is None or last.snapshot != snapshot:
                if last and utcnow() - last.snapshot_at < SNAPSHOT_COALESCE \
                        and last.interaction_count == profile.signal_count:
                    last.snapshot = snapshot
                else:
                    self.db.add(
                        PreferenceHistory(
                            user_id=self.user_id, trigger="profile_update",
                            interaction_count=profile.signal_count, snapshot=snapshot,
                        )
                    )
        self.db.commit()

    def _persist_vectors(self, context: Context) -> None:
        catalog, profile = context.catalog, context.profile
        vectors = {}
        for kind, group in (("semantic_positive", profile.liked),
                            ("semantic_negative", profile.disliked)):
            if group:
                positions = [p for p, _ in group]
                weights = np.array([w for _, w in group], dtype=np.float32)
                vector = (weights[:, None] * catalog.embeddings[positions]).sum(axis=0)
                vectors[kind] = vector / (np.linalg.norm(vector) or 1.0)
        self.db.execute(
            delete(UserPreferenceVector).where(UserPreferenceVector.user_id == self.user_id)
        )
        for kind, vector in vectors.items():
            self.db.add(
                UserPreferenceVector(
                    user_id=self.user_id, kind=kind, model_name=catalog.embedder.name,
                    dim=len(vector), vector=vector.astype(np.float32).tobytes(),
                )
            )

    # -- helpers -----------------------------------------------------------------

    def candidates(
        self, media_type: str | None = None, *, include_watchlist: bool = False
    ) -> list[int]:
        """Positions of titles the user has not watched, rated, saved or rejected."""
        context = self.context()
        excluded = set(context.profile.excluded)
        if include_watchlist:
            for title_id, interaction in context.profile.interactions.items():
                only_saved = interaction.watchlist and not (
                    interaction.status or interaction.rating is not None or interaction.reaction
                    or interaction.interest or interaction.watch_count or interaction.onboarding
                )
                if only_saved:
                    excluded.discard(title_id)
        today = date.today()
        return [
            position for position, item in enumerate(context.catalog.items)
            if item.id not in excluded
            and (media_type is None or item.media_type == media_type)
            and (item.release_date is None or item.release_date <= today)
        ]

    def not_rejected(self, positions: list[int]) -> list[int]:
        context = self.context()
        out = []
        for position in positions:
            interaction = context.profile.interactions.get(context.catalog.items[position].id)
            if interaction and (
                interaction.reaction == "disliked" or interaction.interest
                or interaction.onboarding == "dislike" or (interaction.rating or 5) <= 2
            ):
                continue
            out.append(position)
        return out

    def extras(self, position: int, exploration: bool = False) -> dict:
        context = self.context()
        match = context.scored.match
        return {
            "match": None if match is None else int(match[position]),
            "is_exploration": exploration,
            "explanations": explain(
                context.catalog, context.profile, context.scored, position,
                exploration=exploration,
            ),
        }

    def cards(self, picks: list[tuple[int, bool]], explained: bool = True) -> list[dict]:
        context = self.context()
        extras = {}
        for position, exploration in picks:
            title_id = context.catalog.items[position].id
            if explained:
                extras[title_id] = self.extras(position, exploration)
            else:
                match = context.scored.match
                extras[title_id] = {
                    "match": None if match is None else int(match[position])
                }
        ids = [context.catalog.items[p].id for p, _ in picks]
        return title_presenter.cards(self.db, self.user_id, ids, extras)

    def annotate(self, ids: list[int], extras: dict[int, dict] | None = None) -> list[dict]:
        """Cards for any list of titles, with match scores where the profile allows."""
        context = self.context()
        merged: dict[int, dict] = {}
        for title_id in ids:
            position = context.catalog.index.get(title_id)
            entry = dict((extras or {}).get(title_id, {}))
            if position is not None and context.scored.match is not None:
                entry["match"] = int(context.scored.match[position])
            merged[title_id] = entry
        return title_presenter.cards(self.db, self.user_id, ids, merged)

    def log(self, section: str, items: list[dict], context_key: str = "") -> None:
        """Remember what was shown so acceptance and explanations can be audited."""
        context = self.context()
        # Two simultaneous page loads must not both insert the same row.
        with _log_lock:
            self._log_rows(context, section, items, context_key)
            self.db.commit()

    def _log_rows(
        self, context: Context, section: str, items: list[dict], context_key: str
    ) -> None:
        existing = {
            row.title_id: row
            for row in self.db.scalars(
                select(RecommendationResult).where(
                    RecommendationResult.user_id == self.user_id,
                    RecommendationResult.section == section,
                    RecommendationResult.context_key == context_key,
                )
            )
        }
        for rank, item in enumerate(items):
            position = context.catalog.index.get(item["id"])
            if position is None:
                continue
            row = existing.get(item["id"])
            if row and row.profile_revision == context.revision:
                continue
            new = row is None
            if new:
                row = RecommendationResult(
                    user_id=self.user_id, title_id=item["id"], section=section,
                    context_key=context_key,
                )
                self.db.add(row)
                existing[item["id"]] = row
            row.rank, row.score = rank, float(context.scored.final[position])
            row.match_score = item.get("match")
            row.components = context.scored.breakdown(position)
            row.is_exploration = item.get("is_exploration", False)
            row.profile_revision = context.revision
            row.explanations = [
                RecommendationExplanation(
                    kind=e["kind"], text=e["text"], evidence=e["evidence"], weight=e["weight"]
                )
                for e in item.get("explanations", [])
            ]

    # -- sections ----------------------------------------------------------------

    def recommend(
        self, media_type: str | None = None, k: int = 24, *, section: str = "recommendations",
        exploration: float | None = None, exclude: set[int] | None = None,
        positions: list[int] | None = None,
    ) -> list[dict]:
        context = self.context()
        ratio = get_settings().exploration_ratio if exploration is None else exploration
        pool = self.candidates(media_type) if positions is None else positions
        if exclude:
            pool = [p for p in pool if context.catalog.items[p].id not in exclude]
        picks = recommend_list(context.catalog, context.profile, context.scored, pool, k, ratio)
        items = self.cards(picks)
        self.log(section, items)
        return items

    def hidden_gems(self, k: int = 16, media_type: str | None = None) -> list[dict]:
        context = self.context()
        catalog = context.catalog
        pool = [
            p for p in self.candidates(media_type)
            if catalog.popularity[p] < 0.5
            and (catalog.items[p].vote_average is None or catalog.items[p].vote_average >= 6.8)
        ]
        adjusted = context.scored.final - 0.08 * catalog.popularity
        picks = diversify(catalog, adjusted, pool, k)
        items = self.cards([(p, False) for p in picks])
        self.log("hidden_gems", items)
        return items

    def because_you_liked(self, limit: int = 3, size: int = 12) -> list[dict]:
        context = self.context()
        catalog, profile = context.catalog, context.profile
        sources = sorted(
            (
                (signal.weight, signal.at.timestamp() if signal.at else 0, title_id)
                for title_id, signal in profile.signals.items() if signal.weight >= 0.4
            ),
            reverse=True,
        )
        allowed = set(self.candidates())
        used: set[int] = set()
        sections = []
        for _, _, title_id in sources:
            neighbours = [
                (p, s) for p, s in similar_titles(catalog, title_id, 80, same_type=False)
                if p in allowed and p not in used
            ]
            if len(neighbours) < 4:
                continue
            source = catalog.index[title_id]
            blended = np.full(len(catalog), -1.0)
            for position, similarity in neighbours:
                blended[position] = 0.65 * similarity + 0.35 * context.scored.final[position]
            picks = diversify(
                catalog, blended, [p for p, _ in neighbours[:40]], size, relevance_weight=0.82
            )
            used.update(picks)
            items = self.cards([(p, False) for p in picks])
            name = catalog.items[source].title
            for item in items:
                shared = shared_characteristics(
                    catalog, catalog.index[item["id"]], source
                )
                if shared:
                    reason = {
                        "kind": "similar_title", "weight": 1.0,
                        "text": f"Shares {', '.join(shared)} with {name}.",
                        "evidence": {"title_id": title_id, "shared": shared},
                    }
                    item["explanations"] = [reason, *item["explanations"]][:3]
            self.log(f"because:{title_id}", items)
            sections.append(
                {"id": f"because-{title_id}", "title": f"Because you liked {name}",
                 "source_title_id": title_id, "items": items}
            )
            if len(sections) >= limit:
                break
        return sections

    def collections(self, limit: int = 6) -> list[dict]:
        context = self.context()
        built = build_collections(
            context.catalog, context.profile, context.scored, self.candidates(), limit=limit
        )
        return [
            {"id": c["id"], "title": c["title"], "description": c["description"],
             "items": self.cards([(p, False) for p in c["positions"]], explained=False)}
            for c in built
        ]

    def trending(self, media_type: str, k: int = 18) -> dict:
        context = self.context()
        catalog = context.catalog
        entries = self.db.scalars(
            select(TitleListEntry)
            .where(TitleListEntry.list_key == f"{media_type}:trending")
            .order_by(TitleListEntry.rank)
        ).all()
        positions = [catalog.index[e.title_id] for e in entries if e.title_id in catalog.index]
        if positions:
            title, note, updated = "Trending now", "From TMDB's weekly trending list.", \
                entries[0].fetched_at
        else:
            cutoff = date.today() - timedelta(days=3 * 365)
            pool = [
                p for p, i in enumerate(catalog.items)
                if i.media_type == media_type and i.release_date
                and cutoff <= i.release_date <= date.today()
            ]
            positions = sorted(pool, key=lambda p: -catalog.popularity[p])
            title = "Popular recent releases"
            note = ("No live trending feed is available from the configured providers; "
                    "ordered by popularity among releases of the last three years.")
            updated = None
        picks = self.not_rejected(positions)[:k]
        return {"title": title, "note": note, "updated_at": updated,
                "items": self.cards([(p, False) for p in picks], explained=False)}

    def top_rated(self, media_type: str, k: int = 18) -> list[dict]:
        context = self.context()
        catalog = context.catalog
        pool = [
            p for p, i in enumerate(catalog.items)
            if i.media_type == media_type and i.vote_average
            and (i.vote_count is None or i.vote_count >= 50)
        ]
        votes = [catalog.items[p].vote_count for p in pool if catalog.items[p].vote_count]
        prior = float(np.median(votes)) if votes else 100.0
        mean = float(np.mean([catalog.items[p].vote_average for p in pool])) if pool else 0.0

        def weighted(position):
            item = catalog.items[position]
            count = item.vote_count or prior
            return (count * item.vote_average + prior * mean) / (count + prior)

        picks = self.not_rejected(sorted(pool, key=weighted, reverse=True))[:k]
        return self.cards([(p, False) for p in picks], explained=False)

    def new_releases(self, k: int = 18, days: int = 270) -> list[dict]:
        context = self.context()
        catalog = context.catalog
        today = date.today()
        pool = [
            p for p, i in enumerate(catalog.items)
            if i.release_date and today - timedelta(days=days) <= i.release_date <= today
        ]
        pool.sort(key=lambda p: (-(catalog.popularity[p] + context.scored.final[p])))
        picks = self.not_rejected(pool)[:k]
        return self.cards([(p, False) for p in picks], explained=False)

    def daily(self, k: int = 5, today: date | None = None) -> dict:
        """A few picks fixed for the day, never repeating earlier daily picks."""
        context = self.context()
        catalog = context.catalog
        key = (today or date.today()).isoformat()
        stored = self.db.scalars(
            select(RecommendationResult)
            .where(RecommendationResult.user_id == self.user_id,
                   RecommendationResult.section == "daily",
                   RecommendationResult.context_key == key)
            .order_by(RecommendationResult.rank)
        ).all()
        allowed = set(self.candidates())
        if stored:
            picks = [
                (catalog.index[r.title_id], r.is_exploration) for r in stored
                if catalog.index.get(r.title_id) in allowed
            ]
            return {"date": key, "items": self.cards(picks)}
        seen = set(
            self.db.scalars(
                select(RecommendationResult.title_id).where(
                    RecommendationResult.user_id == self.user_id,
                    RecommendationResult.section == "daily",
                )
            )
        )
        pool = [p for p in allowed if catalog.items[p].id not in seen]
        picks = recommend_list(
            catalog, context.profile, context.scored, sorted(pool), k,
            max(get_settings().exploration_ratio, 0.2),
        )
        items = self.cards(picks)
        self.log("daily", items, key)
        return {"date": key, "items": items}

    def home(self) -> dict:
        context = self.context()
        sections: list[dict] = []
        used: set[int] = set()

        def add(identifier, title, items, subtitle="", **extra):
            if items:
                sections.append(
                    {"id": identifier, "title": title, "subtitle": subtitle, "items": items,
                     **extra}
                )

        picks = self.recommend(None, 18, section="continue_discovering")
        used.update(i["id"] for i in picks)
        add("continue", "Continue discovering", picks,
            "Picked for you, with a little exploration mixed in.")
        daily = self.daily()
        add("daily", "Today's discoveries", daily["items"], "A small set that changes daily.")
        used.update(i["id"] for i in daily["items"])
        for media, label in (("movie", "Recommended movies"), ("tv", "Recommended TV series")):
            items = self.recommend(media, 16, section=media, exclude=used)
            used.update(i["id"] for i in items)
            add(f"recommended-{media}", label, items)
        for section in self.because_you_liked():
            add(section["id"], section["title"], section["items"])
        add("hidden-gems", "Hidden gems", self.hidden_gems(),
            "Lesser-known titles that fit your taste.")
        for collection in self.collections(4):
            add(f"collection-{collection['id']}", collection["title"], collection["items"],
                collection["description"])
        add("new", "New releases", self.new_releases(),
            "Released or premiered in the last nine months.")
        for media, label in (("movie", "movies"), ("tv", "TV series")):
            trending = self.trending(media)
            add(f"trending-{media}", f"{trending['title']}: {label}", trending["items"],
                trending["note"])
        add("top-movie", "Top-rated movies", self.top_rated("movie"))
        add("top-tv", "Top-rated TV series", self.top_rated("tv"))
        hero = picks[0] if picks else None
        return {
            "hero": hero,
            "sections": sections,
            "profile": {
                "maturity": round(context.profile.maturity, 3),
                "signals": context.profile.signal_count,
                "has_evidence": context.profile.has_evidence,
            },
            "catalog_size": len(context.catalog),
        }

    # -- single title ------------------------------------------------------------

    def match_for(self, title_id: int) -> dict:
        context = self.context(require=title_id)
        position = context.catalog.index.get(title_id)
        if position is None:
            raise NotFoundError("Title not found.")
        extras = self.extras(position)
        traits = context.catalog.trait_scores(position)
        evidence = context.catalog.trait_evidence[position]
        return {
            "match": extras["match"],
            "explanations": extras["explanations"],
            "components": context.scored.breakdown(position),
            "weights": context.scored.weights,
            "traits": [
                {"id": t, "label": TRAIT_BY_ID[t].label, "score": round(s, 2),
                 "evidence": evidence.get(t, []),
                 "affinity": round(context.profile.affinity.get(f"trait:{t}", 0.0), 3)}
                for t, s in sorted(traits.items(), key=lambda kv: -kv[1]) if s >= PRESENT
            ],
            "characteristics": self.characteristics(position),
            "note": "An internal estimate of how well this fits your taste, not a "
                    "probability that you will enjoy it.",
        }

    def characteristics(self, position: int, limit: int = 8) -> list[dict]:
        """Features of a title that most influence this user's score."""
        context = self.context()
        keys = [
            k for k in context.catalog.space.maps[position]
            if k.split(":")[0] in ("genre", "kw", "director", "creator", "cast", "lang",
                                   "runtime")
        ]
        keys += [
            f"trait:{t}" for t, s in context.catalog.trait_scores(position).items()
            if s >= PRESENT
        ]
        priority = {"trait": 0, "genre": 1, "director": 2, "creator": 2, "kw": 3}
        keys.sort(
            key=lambda k: (-abs(context.profile.affinity.get(k, 0.0)),
                           priority.get(k.split(":")[0], 5))
        )
        return [
            {"key": k, "label": feature_label(k),
             "affinity": round(context.profile.affinity.get(k, 0.0), 3)}
            for k in keys[:limit]
        ]

    def similar(self, title_id: int, k: int = 18) -> list[dict]:
        context = self.context(require=title_id)
        catalog = context.catalog
        source = catalog.index.get(title_id)
        if source is None:
            raise NotFoundError("Title not found.")
        neighbours = similar_titles(catalog, title_id, 60)
        allowed = set(self.not_rejected([p for p, _ in neighbours]))
        picks = [p for p, _ in neighbours if p in allowed][:k]
        items = self.cards([(p, False) for p in picks], explained=False)
        for item in items:
            shared = shared_characteristics(catalog, catalog.index[item["id"]], source)
            if shared:
                item["explanations"] = [{
                    "kind": "similar_title", "weight": 1.0,
                    "text": f"In common: {', '.join(shared)}.",
                    "evidence": {"title_id": title_id, "shared": shared},
                }]
        return items

    # -- calibration -------------------------------------------------------------

    @staticmethod
    def calibration_samples(db: Session) -> list[tuple[float, bool]]:
        """(score at recommendation time, whether the later opinion was positive)."""
        samples: dict[tuple[int, int], tuple[float, bool]] = {}
        shown: dict[tuple[int, int], tuple] = {}
        for row in db.scalars(
            select(RecommendationResult).order_by(RecommendationResult.first_shown_at.desc())
        ):
            shown[(row.user_id, row.title_id)] = (row.first_shown_at, row.score)
        for model in (UserRating, RecommendationFeedback):
            for row in db.scalars(select(model)):
                key = (row.user_id, row.title_id)
                if key not in shown or row.updated_at <= shown[key][0]:
                    continue
                if model is UserRating:
                    if row.rating != 3:
                        samples[key] = (shown[key][1], row.rating > 3)
                elif row.feedback_type in ("loved", "liked", *REJECTING):
                    samples.setdefault(
                        key, (shown[key][1], row.feedback_type in ("loved", "liked"))
                    )
        return list(samples.values())
