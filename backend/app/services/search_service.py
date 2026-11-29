"""Filtered search, natural-language discovery, modes, comparison and the decision helper."""

from __future__ import annotations

from datetime import date

import numpy as np
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationFailed
from app.ml.content_based import similarity_matrix
from app.ml.diversity import diversify
from app.ml.explanations import feature_label
from app.ml.query_parser import EUROPE, ParsedQuery, parse_query
from app.ml.semantic_recommendations import semantic_search
from app.ml.traits import PRESENT, TRAIT_BY_ID
from app.models import metadata as m
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    COUNTRY_NAMES,
    LANGUAGE_NAMES,
    search_key,
)
from app.services import title_presenter
from app.services.recommendation_service import RecommendationService
from app.services.sentiment_service import SentimentService

SORTS = ("relevance", "popularity", "rating", "release_date", "oldest", "title", "match")


class SearchFilters(BaseModel):
    q: str = Field("", max_length=200)
    media_type: str | None = Field(None, pattern="^(movie|tv)$")
    genres: list[str] = Field(default_factory=list)
    language: str | None = Field(None, max_length=8)
    country: str | None = Field(None, max_length=8)
    year: int | None = Field(None, ge=1870, le=2100)
    year_min: int | None = Field(None, ge=1870, le=2100)
    year_max: int | None = Field(None, ge=1870, le=2100)
    rating_min: float | None = Field(None, ge=0, le=10)
    runtime_min: int | None = Field(None, ge=0, le=1000)
    runtime_max: int | None = Field(None, ge=0, le=1000)
    seasons_min: int | None = Field(None, ge=0)
    seasons_max: int | None = Field(None, ge=0)
    episodes_min: int | None = Field(None, ge=0)
    episodes_max: int | None = Field(None, ge=0)
    popularity: str | None = Field(None, pattern="^(popular|niche)$")
    certification: str | None = Field(None, max_length=20)
    streaming_provider: str | None = Field(None, max_length=120)
    region: str | None = Field(None, max_length=2)
    series_kind: str | None = Field(None, pattern="^(limited|long_running|completed|airing)$")
    hide_seen: bool = False
    sort: str = "relevance"
    page: int = Field(1, ge=1, le=1000)
    page_size: int = Field(24, ge=1, le=60)


class DecisionRequest(BaseModel):
    minutes: int | None = Field(None, ge=10, le=1000)
    genres: list[str] = Field(default_factory=list, max_length=8)
    mood: str | None = Field(None, max_length=20)
    media_type: str | None = Field(None, pattern="^(movie|tv)$")
    language: str | None = Field(None, max_length=8)
    intensity: str = Field("any", pattern="^(any|light|moderate|intense)$")


MOODS: dict[str, tuple[list[str], list[str], str]] = {
    # mood: (wanted traits, wanted genres, label)
    "relaxed": (["light"], ["comedy", "family"], "something relaxing"),
    "thrilled": (["fast_paced", "twist"], ["thriller", "action"], "a thrill"),
    "thoughtful": (["philosophical", "psychological"], [], "something to think about"),
    "emotional": (["emotional", "character_driven"], ["drama", "romance"], "to feel something"),
    "curious": (["mind_bending", "investigation"], ["mystery"], "a puzzle"),
    "dark": (["dark", "atmospheric"], ["thriller", "crime", "horror"], "something dark"),
    "funny": (["light"], ["comedy"], "a laugh"),
    "immersed": (["worldbuilding", "imaginative"], ["fantasy", "science-fiction"],
                 "another world"),
}


def _ranked_unit(values: np.ndarray) -> np.ndarray:
    return 1 / (1 + np.exp(-values))


class SearchService:
    def __init__(self, db: Session, user_id: int):
        self.db = db
        self.user_id = user_id
        self.recommendations = RecommendationService(db, user_id)

    # -- filtered search ----------------------------------------------------------

    def _statement(self, f: SearchFilters) -> Select:
        t = m.Title
        statement = select(t.id)
        if f.media_type:
            statement = statement.where(t.media_type == f.media_type)
        key = search_key(f.q)
        if f.q.strip() and not key:  # only punctuation: nothing can match
            statement = statement.where(t.id < 0)
        elif key:
            escaped = f.q.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
            statement = statement.where(
                or_(
                    t.search_title.like(f"%{key}%"),
                    t.original_title.ilike(f"%{escaped}%", escape="\\"),
                )
            )
        for genre in f.genres:
            # JSON containment differs per database, so match canonical ids in Python.
            ids = [
                g.id for g in self.db.scalars(select(m.Genre))
                if genre in (g.canonical or []) or g.slug == genre
            ]
            statement = statement.where(
                t.id.in_(select(m.TitleGenre.title_id).where(m.TitleGenre.genre_id.in_(ids)))
            )
        if f.language:
            statement = statement.where(t.original_language == f.language.lower())
        if f.country:
            statement = statement.where(
                t.id.in_(
                    select(m.TitleCountry.title_id).where(
                        m.TitleCountry.country_code == f.country.upper()
                    )
                )
            )
        if f.year:
            statement = statement.where(t.release_year == f.year)
        if f.year_min:
            statement = statement.where(t.release_year >= f.year_min)
        if f.year_max:
            statement = statement.where(t.release_year <= f.year_max)
        if f.rating_min is not None:
            statement = statement.where(t.vote_average >= f.rating_min)
        if f.runtime_min is not None:
            statement = statement.where(t.runtime_minutes >= f.runtime_min)
        if f.runtime_max is not None:
            statement = statement.where(t.runtime_minutes <= f.runtime_max)
        if f.certification:
            statement = statement.where(t.certification == f.certification)
        tv_conditions = []
        for column, low, high in (
            (m.TVShow.number_of_seasons, f.seasons_min, f.seasons_max),
            (m.TVShow.number_of_episodes, f.episodes_min, f.episodes_max),
        ):
            if low is not None:
                tv_conditions.append(column >= low)
            if high is not None:
                tv_conditions.append(column <= high)
        if tv_conditions:
            statement = statement.where(
                t.id.in_(select(m.TVShow.title_id).where(*tv_conditions))
            )
        if f.streaming_provider:
            conditions = [m.TitleStreaming.provider_name == f.streaming_provider]
            if f.region:
                conditions.append(m.TitleStreaming.country == f.region.upper())
            statement = statement.where(
                t.id.in_(select(m.TitleStreaming.title_id).where(*conditions))
            )
        return statement

    def search(self, f: SearchFilters) -> dict:
        if f.sort not in SORTS:
            raise ValidationFailed("Unknown sort order.")
        ids = list(self.db.scalars(self._statement(f)))
        context = self.recommendations.context()
        catalog = context.catalog
        if any(i not in catalog.index for i in ids):
            context = self.recommendations.context(
                require=next(i for i in ids if i not in catalog.index)
            )
            catalog = context.catalog
        positions = [catalog.index[i] for i in ids if i in catalog.index]
        if f.series_kind:
            positions = [
                p for p in positions if f.series_kind in catalog.items[p].series_kinds
            ]
        if f.popularity:
            positions = [
                p for p in positions
                if (catalog.popularity[p] >= 0.6) == (f.popularity == "popular")
            ]
        if f.hide_seen:
            positions = [
                p for p in positions if catalog.items[p].id not in context.profile.excluded
            ]
        key = search_key(f.q)

        def relevance(p):
            name = search_key(catalog.items[p].title)
            rank = 0 if name == key else 1 if name.startswith(key) else 2
            return (rank if key else 0, -catalog.popularity[p], -catalog.quality[p])

        orders = {
            "relevance": relevance,
            "popularity": lambda p: -catalog.popularity[p],
            "rating": lambda p: (-(catalog.items[p].vote_average or -1), -catalog.quality[p]),
            "release_date": lambda p: -(catalog.items[p].release_date or date.min).toordinal(),
            "oldest": lambda p: (catalog.items[p].release_date or date.max).toordinal(),
            "title": lambda p: catalog.items[p].title.casefold(),
            "match": lambda p: -context.scored.final[p],
        }
        positions.sort(key=lambda p: (orders[f.sort](p), catalog.items[p].id))
        start = (f.page - 1) * f.page_size
        window = positions[start : start + f.page_size]
        return {
            "items": self.recommendations.cards([(p, False) for p in window], explained=False),
            "total": len(positions),
            "page": f.page,
            "page_size": f.page_size,
            "pages": max(1, -(-len(positions) // f.page_size)),
        }

    def facets(self, media_type: str | None = None) -> dict:
        t = m.Title

        def counted(statement):
            if media_type:
                statement = statement.where(t.media_type == media_type)
            return self.db.execute(statement).all()

        genres: dict[str, int] = {}
        for canonical, count in (
            (row[1], row[2]) for row in counted(
                select(m.Genre.id, m.Genre.canonical, func.count())
                .join(m.TitleGenre, m.TitleGenre.genre_id == m.Genre.id)
                .join(t, t.id == m.TitleGenre.title_id)
                .group_by(m.Genre.id)
            )
        ):
            for slug in canonical or []:
                genres[slug] = genres.get(slug, 0) + count
        languages = counted(
            select(t.original_language, func.count())
            .where(t.original_language.is_not(None)).group_by(t.original_language)
        )
        countries = counted(
            select(m.TitleCountry.country_code, func.count())
            .join(t, t.id == m.TitleCountry.title_id).group_by(m.TitleCountry.country_code)
        )
        certifications = counted(
            select(t.certification, func.count())
            .where(t.certification.is_not(None)).group_by(t.certification)
        )
        streaming = counted(
            select(m.TitleStreaming.provider_name, func.count(func.distinct(t.id)))
            .join(t, t.id == m.TitleStreaming.title_id)
            .group_by(m.TitleStreaming.provider_name)
        )
        regions = self.db.scalars(
            select(m.TitleStreaming.country).distinct().order_by(m.TitleStreaming.country)
        ).all()
        years = self.db.execute(
            select(func.min(t.release_year), func.max(t.release_year))
        ).one()

        def options(rows, names=None, limit=80):
            ordered = sorted(rows, key=lambda r: -r[1])[:limit]
            return [{"value": v, "label": (names or {}).get(v, v), "count": c}
                    for v, c in ordered]

        return {
            "genres": options(genres.items(), CANONICAL_GENRES),
            "languages": options(languages, LANGUAGE_NAMES),
            "countries": options(countries, COUNTRY_NAMES),
            "certifications": options(certifications),
            "streaming_providers": options(streaming),
            "streaming_regions": [
                {"value": c, "label": COUNTRY_NAMES.get(c, c)} for c in regions
            ],
            "year_min": years[0],
            "year_max": years[1],
        }

    def suggest(self, query: str, limit: int = 8) -> dict:
        key = search_key(query)
        if len(key) < 2:
            return {"titles": [], "people": []}
        rows = self.db.scalars(
            select(m.Title)
            .where(m.Title.search_title.like(f"%{key}%"))
            .order_by(
                m.Title.search_title.like(f"{key}%").desc(), m.Title.popularity.desc()
            )
            .limit(limit)
        ).all()
        typed = query.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
        people = self.db.execute(
            select(m.Person.id, m.Person.name, m.Person.known_for)
            .where(m.Person.name.ilike(f"%{typed}%", escape="\\"))
            .order_by(m.Person.name.ilike(f"{typed}%", escape="\\").desc(), m.Person.name)
            .limit(5)
        ).all()
        return {
            "titles": [
                {"id": t.id, "title": t.title, "media_type": t.media_type,
                 "year": t.release_year,
                 "poster_url": title_presenter.thumbnail(t.display_poster_url)}
                for t in rows
            ],
            "people": [{"id": i, "name": n, "known_for": k} for i, n, k in people],
        }

    # -- natural-language discovery -------------------------------------------------

    def _passes(self, item, q: ParsedQuery, relaxed: set[str]) -> bool:
        if q.media_type and item.media_type != q.media_type:
            return False
        if set(item.genres) & set(q.excluded_genres):
            return False
        if q.genres:
            matched = set(item.genres) & set(q.genres)
            required = 1 if "genres" in relaxed or len(q.genres) > 2 else len(q.genres)
            if len(matched) < required:
                return False
        if q.languages and item.language not in q.languages:
            return False
        if q.countries and not set(item.countries) & set(q.countries):
            # European queries also accept the main European languages.
            if not (set(q.countries) >= set(EUROPE)
                    and item.language in ("fr", "de", "es", "it", "sv", "da", "no", "pl")):
                return False
        if q.non_english and item.language in (None, "en"):
            return False
        slack = 5 if "years" in relaxed else 0
        if q.year_min and (item.year is None or item.year < q.year_min - slack):
            return False
        if q.year_max and (item.year is None or item.year > q.year_max + slack):
            return False
        if "length" not in relaxed:
            if q.runtime_max and (not item.runtime or item.runtime > q.runtime_max):
                return False
            if q.runtime_min and (not item.runtime or item.runtime < q.runtime_min):
                return False
            if q.max_seasons and item.media_type == "tv" and (
                not item.seasons or item.seasons > q.max_seasons
            ):
                return False
        if "series" not in relaxed and q.series_kinds:
            if not set(q.series_kinds) <= set(item.series_kinds):
                return False
        return True

    def discover(self, text: str, limit: int = 18) -> dict:
        text = text.strip()
        if len(text) < 3:
            raise ValidationFailed("Describe what you would like to watch.")
        context = self.recommendations.context()
        catalog, profile = context.catalog, context.profile
        query = parse_query(text, catalog)
        available = [
            p for p in self.recommendations.candidates(include_watchlist=True)
            if catalog.items[p].id not in query.similar_to
        ]
        relaxed: set[str] = set()
        pool = [p for p in available if self._passes(catalog.items[p], query, relaxed)]
        # Loosen the least essential constraints only when almost nothing matches.
        for name, wanted in (
            ("genres", bool(query.genres)),
            ("length", bool(query.runtime_max or query.runtime_min or query.max_seasons)),
            ("series", bool(query.series_kinds)),
            ("years", bool(query.year_min or query.year_max)),
        ):
            if len(pool) >= 5 or not wanted:
                continue
            relaxed.add(name)
            pool = [p for p in available if self._passes(catalog.items[p], query, relaxed)]
        if query.underrated:
            lesser = [p for p in pool if catalog.popularity[p] < 0.55]
            pool = lesser if len(lesser) >= 3 else pool

        size = len(catalog)
        parts: list[tuple[float, np.ndarray]] = []
        if query.semantic_text:
            parts.append((0.30, _ranked_unit(semantic_search(catalog, query.semantic_text))))
        if query.traits or query.avoid_traits:
            value = np.zeros(size)
            for position in range(size):
                traits = catalog.trait_scores(position)
                wanted = [traits.get(t, 0) for t in query.traits]
                unwanted = [traits.get(t, 0) for t in query.avoid_traits]
                value[position] = (np.mean(wanted) if wanted else 0.5) - (
                    0.6 * np.mean(unwanted) if unwanted else 0
                )
            parts.append((0.32, np.clip(value, 0, 1)))
        references = [catalog.index[i] for i in query.similar_to if i in catalog.index]
        if references:
            near = similarity_matrix(catalog, references, list(range(size))).mean(axis=0)
            top = float(np.quantile(near, 0.98)) or 1.0
            parts.append((0.45, np.clip(near / top, 0, 1)))
        if query.genres:
            parts.append(
                (0.12, np.array([
                    len(set(i.genres) & set(query.genres)) / len(query.genres)
                    for i in catalog.items
                ]))
            )
        parts.append((0.28 if query.acclaimed or query.underrated else 0.12, catalog.quality))
        if query.different:
            familiar = catalog.space.similarity_to(profile.positive_vector)
            parts.append((0.5, 1 - familiar / (familiar.max() or 1.0)))
        else:
            parts.append((0.15, context.scored.final))
        total = sum(w for w, _ in parts)
        score = sum(w * v for w, v in parts) / total
        if query.different:
            pool = [
                p for p in pool
                if not any(profile.affinity.get(f"genre:{g}", 0) < -0.15
                           for g in catalog.items[p].genres)
                and catalog.quality[p] >= np.quantile(catalog.quality, 0.5)
            ] or pool
        picks = diversify(catalog, score, pool, limit, relevance_weight=0.85)
        items = self.recommendations.cards([(p, False) for p in picks], explained=False)
        for item in items:
            item["matched"] = self._matched(catalog.index[item["id"]], query, references)
        return {
            "query": query.to_dict(),
            "interpretation": query.chips(),
            "relaxed": sorted(relaxed),
            "unresolved_reference": query.unresolved_reference,
            "method": f"rule-based parsing with {catalog.embedder.kind} semantic matching",
            "items": items,
        }

    def _matched(self, position: int, query: ParsedQuery, references: list[int]) -> list[str]:
        catalog = self.recommendations.context().catalog
        item = catalog.items[position]
        reasons = [CANONICAL_GENRES[g] for g in query.genres if g in item.genres]
        if (query.languages or query.non_english) and item.language:
            reasons.append(f"{LANGUAGE_NAMES.get(item.language, item.language)} language")
        if (query.year_min or query.year_max) and item.year:
            reasons.append(f"Released {item.year}")
        if (query.runtime_max or query.runtime_min) and item.runtime:
            reasons.append(f"{item.runtime} min")
        traits = catalog.trait_scores(position)
        evidence = catalog.trait_evidence[position]
        for trait in query.traits:
            if traits.get(trait, 0) >= PRESENT:
                detail = f" ({evidence[trait][0]})" if evidence.get(trait) else ""
                reasons.append(f"{TRAIT_BY_ID[trait].label}{detail}")
        if references:
            from app.ml.content_based import shared_characteristics

            shared = shared_characteristics(catalog, position, references[0])
            if shared:
                reasons.append("Shares " + ", ".join(shared))
        return reasons

    # -- modes -----------------------------------------------------------------

    def mode(self, name: str, decade: int | None = None, limit: int = 18) -> dict:
        recs = self.recommendations
        context = recs.context()
        catalog, profile = context.catalog, context.profile
        final = context.scored.final
        candidates = recs.candidates()

        def pick(pool, scores=final):
            return recs.cards(
                [(p, False) for p in diversify(catalog, scores, pool, limit)]
            )

        def where(test, pool=candidates):
            return [p for p in pool if test(p, catalog.items[p])]

        note = ""
        if name == "tonight":
            title = "Find something for tonight"
            items = pick(where(lambda p, i: i.media_type == "tv" or (i.runtime or 999) <= 150))
        elif name == "hidden-gems":
            title, items = "Hidden gems", recs.hidden_gems(limit)
        elif name == "similar-favorites":
            title = "Similar to your favourites"
            liked = [p for p, w in profile.liked if w >= 0.5]
            if liked:
                near = similarity_matrix(catalog, liked, list(range(len(catalog)))).max(axis=0)
                items = pick(candidates, near)
            else:
                items, note = [], "Rate or favourite a few titles first."
        elif name == "outside-comfort-zone":
            title = "Outside your comfort zone"
            familiar = catalog.space.similarity_to(profile.positive_vector)
            pool = where(
                lambda p, i: catalog.quality[p] >= np.quantile(catalog.quality, 0.7)
                and not any(profile.affinity.get(f"genre:{g}", 0) < -0.15 for g in i.genres)
            )
            items = pick(pool, catalog.quality - 0.8 * familiar)
            for item in items:
                item["is_exploration"] = True
        elif name == "acclaimed":
            title = "Critically acclaimed for you"
            pool = where(
                lambda p, i: (i.vote_average or 0) >= 7.5 and (i.vote_count is None
                                                               or i.vote_count >= 100)
            )
            if not pool:
                pool = where(lambda p, i: catalog.popularity[p] >= 0.85)
                note = "No audience ratings available; showing the most widely covered titles."
            items = pick(pool)
        elif name == "underrated":
            title = "Underrated"
            pool = where(
                lambda p, i: catalog.popularity[p] < 0.4
                and (i.vote_average is None or i.vote_average >= 7.0)
            )
            items = pick(pool)
        elif name == "decade":
            decade = decade or 2010
            title = f"Best of the {decade}s"
            items = pick(where(lambda p, i: i.decade == decade),
                         0.5 * final + 0.5 * catalog.quality)
        elif name == "international":
            title = "Best international cinema"
            items = pick(where(lambda p, i: i.language not in (None, "en")),
                         0.6 * final + 0.4 * catalog.quality)
        elif name == "short-movies":
            title = "Short movies"
            items = pick(where(lambda p, i: i.media_type == "movie" and i.runtime
                               and i.runtime <= 100))
        elif name == "limited-series":
            title = "Limited series"
            items = pick(where(lambda p, i: "limited" in i.series_kinds))
        elif name == "completed-series":
            title = "Completed series"
            items = pick(where(lambda p, i: "completed" in i.series_kinds))
        else:
            raise NotFoundError("Unknown discovery mode.")
        return {"mode": name, "title": title, "note": note, "items": items}

    # -- decision assistant ---------------------------------------------------------

    def decide(self, request: DecisionRequest) -> dict:
        recs = self.recommendations
        context = recs.context()
        catalog = context.catalog
        mood_traits, mood_genres, mood_label = MOODS.get(request.mood or "", ([], [], ""))

        def suits(position: int) -> bool:
            item = catalog.items[position]
            traits = catalog.trait_scores(position)
            if request.media_type and item.media_type != request.media_type:
                return False
            if request.language and item.language != request.language:
                return False
            if request.genres and not set(request.genres) & set(item.genres):
                return False
            if request.minutes:
                if not item.runtime or item.runtime > request.minutes + 5:
                    return False
            heavy = traits.get("dark", 0) >= PRESENT or "horror" in item.genres
            if request.intensity == "light" and heavy:
                return False
            if request.intensity == "intense" and not (
                heavy or traits.get("psychological", 0) >= PRESENT
                or set(item.genres) & {"thriller", "war"}
            ):
                return False
            return not (request.intensity == "moderate" and "horror" in item.genres)

        pool = [p for p in recs.candidates(include_watchlist=True) if suits(p)]
        score = context.scored.final.copy()
        if request.mood:
            for position in pool:
                traits = catalog.trait_scores(position)
                fit = max([traits.get(t, 0) for t in mood_traits] or [0])
                fit += 0.5 * bool(set(mood_genres) & set(catalog.items[position].genres))
                score[position] += 0.22 * min(fit, 1.2) - 0.08
        slots = [
            ("tonight", "Best match for tonight", lambda p, i: True),
            ("short", "Best short movie",
             lambda p, i: i.media_type == "movie" and i.runtime and i.runtime <= 105),
            ("binge", "Best series to binge",
             lambda p, i: i.media_type == "tv"
             and ("long_running" in i.series_kinds or (i.seasons or 0) >= 2
                  or "limited" in i.series_kinds)),
            ("gem", "Best hidden gem",
             lambda p, i: catalog.popularity[p] < 0.5 and catalog.quality[p] >= 0.3),
            ("acclaimed", "Best acclaimed movie for your taste",
             lambda p, i: i.media_type == "movie" and (
                 (i.vote_average or 0) >= 7.5
                 or (i.vote_average is None and catalog.popularity[p] >= 0.85))),
        ]
        taken: set[int] = set()
        picks = []
        for slot, label, test in slots:
            options = [p for p in pool if p not in taken and test(p, catalog.items[p])]
            if not options:
                continue
            best = max(options, key=lambda p: (score[p], -catalog.items[p].id))
            taken.add(best)
            card = recs.cards([(best, False)])[0]
            item = catalog.items[best]
            fits = []
            if request.minutes and item.runtime:
                unit = "per episode" if item.media_type == "tv" else "long"
                fits.append(f"{item.runtime} minutes {unit}")
            if request.mood and (
                max([catalog.trait_scores(best).get(t, 0) for t in mood_traits] or [0])
                >= PRESENT or set(mood_genres) & set(item.genres)
            ):
                fits.append(f"suits wanting {mood_label}")
            if card["state"]["watchlist"]:
                fits.append("already on your watchlist")
            picks.append({"slot": slot, "label": label, "fits": fits, "item": card})
        return {
            "picks": picks,
            "considered": len(pool),
            "note": "" if picks else "Nothing fits all of those limits. Try relaxing one.",
        }

    # -- comparison -------------------------------------------------------------

    def compare(self, ids: list[int]) -> dict:
        ids = list(dict.fromkeys(ids))
        if not 2 <= len(ids) <= 4:
            raise ValidationFailed("Choose between two and four different titles.")
        titles = title_presenter.load_titles(self.db, ids)
        if len(titles) != len(ids):
            raise NotFoundError("One of those titles was not found.")
        if len({t.media_type for t in titles.values()}) > 1:
            raise ValidationFailed("Compare movies with movies, or series with series.")
        recs = self.recommendations
        sentiment = SentimentService(self.db)
        rows = []
        context = recs.context()
        for title_id in ids:
            context = recs.context(require=title_id)
        for title_id in ids:
            title = self.db.get(m.Title, title_id)
            position = context.catalog.index[title_id]
            item = context.catalog.items[position]
            match = recs.match_for(title_id)
            rows.append(
                title_presenter.cards(self.db, self.user_id, [title_id])[0]
                | {
                    "match": match["match"], "explanations": match["explanations"],
                    "components": match["components"], "traits": match["traits"],
                    "cast": item.cast[:6], "directors": item.directors or item.creators,
                    "countries": item.countries,
                    "popularity_percentile": round(
                        100 * float(context.catalog.popularity[position])
                    ),
                    "imdb_rating": title.imdb_rating,
                    "sentiment": sentiment.stored_summary(title_id),
                }
            )
        return {"items": rows, "verdict": self._verdict(rows, context)}

    def _verdict(self, rows: list[dict], context) -> str:
        if any(r["match"] is None for r in rows):
            return ("Rate a few titles or complete onboarding to compare these against your "
                    "taste.")
        ranked = sorted(rows, key=lambda r: -context.scored.final[context.catalog.index[r["id"]]])
        best, second = ranked[0], ranked[1]
        if best["match"] - second["match"] < 4:
            return (f"{best['title']} and {second['title']} suit your preferences about "
                    "equally well.")
        first = context.catalog.index[best["id"]]
        other = context.catalog.index[second["id"]]

        def keys(position):
            found = set(context.catalog.space.maps[position])
            found |= {
                f"trait:{t}" for t, s in context.catalog.trait_scores(position).items()
                if s >= PRESENT
            }
            return found

        affinity = context.profile.affinity
        advantages = sorted(
            (k for k in keys(first) - keys(other)
             if affinity.get(k, 0) > 0.15
             and k.split(":")[0] in ("trait", "genre", "director", "kw", "lang", "creator")),
            key=lambda k: -affinity[k],
        )[:2]
        base = f"{best['title']} is a better match for your preferences than {second['title']}"
        if not advantages:
            return base + " based on its overall similarity to what you have enjoyed."
        def phrase(key: str) -> str:
            if key.startswith("trait:"):
                return TRAIT_BY_ID[key[6:]].phrase
            label = feature_label(key)
            return f"{label.lower()} stories" if key.startswith("genre:") else label

        reasons = " and ".join(phrase(k) for k in advantages)
        return f"{base} because you have responded well to {reasons}."
