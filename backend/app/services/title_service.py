"""Title detail, provider lists, related titles, streaming and people."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.database.vector_store import nearest_titles
from app.models import metadata as m
from app.models.user import User
from app.providers.provider_factory import get_providers
from app.services import title_presenter
from app.services.interaction_service import InteractionService
from app.services.metadata_service import MetadataService
from app.services.recommendation_service import RecommendationService
from app.services.search_service import SearchFilters, SearchService
from app.services.sentiment_service import SentimentService

PROVIDER_LISTS = {
    "movie": ("popular", "now_playing", "upcoming"),
    "tv": ("popular", "on_the_air", "airing_today", "upcoming"),
}


class TitleService:
    def __init__(self, db: Session, user: User):
        self.db = db
        self.user = user
        self.recommendations = RecommendationService(db, user.id)

    def get(self, title_id: int, media_type: str | None = None) -> m.Title:
        title = self.db.get(m.Title, title_id)
        if title is None or (media_type and title.media_type != media_type):
            raise NotFoundError("Title not found.")
        return title

    def _detail(self, title: m.Title, warning: str | None) -> dict:
        data = title_presenter.detail_data(self.db, title)
        interactions = InteractionService(self.db, self.user.id)
        data["state"] = interactions.state(title.id)
        if title.media_type == "tv":
            data["progress"] = interactions.progress(title.id)
        factory = get_providers()
        data["attribution"] = [
            provider.attribution
            for provider in (factory.get(name) for name in data["external_ids"])
            if provider
        ]
        data["warning"] = warning
        data["sentiment"] = SentimentService(self.db).stored_summary(title.id)
        return data

    def detail(self, title_id: int, media_type: str | None = None) -> dict:
        """Full detail, fetching from providers only when the saved copy is stale."""
        title = self.get(title_id, media_type)
        warning = MetadataService(self.db).ensure_details(title)
        self.db.refresh(title)
        return self._detail(title, warning)

    def refresh(self, title_id: int) -> dict:
        title = self.get(title_id)
        metadata = MetadataService(self.db)
        warning = metadata.ensure_details(title, force=True)
        metadata.refresh_reviews(title)
        self.db.refresh(title)
        return self._detail(title, warning)

    def provider_list(self, media_type: str, name: str) -> dict:
        recs = self.recommendations
        if name == "trending":
            return recs.trending(media_type, 40)
        if name == "top_rated":
            return {"title": "Top rated", "note": "Weighted by vote count.",
                    "items": recs.top_rated(media_type, 40)}
        if name not in PROVIDER_LISTS[media_type]:
            raise NotFoundError("Unknown list.")
        statement = (
            select(m.TitleListEntry)
            .where(m.TitleListEntry.list_key == f"{media_type}:{name}")
            .order_by(m.TitleListEntry.rank).limit(40)
        )
        found = self.db.scalars(statement).all()
        if not found:  # on-demand fetch the first time a list is opened
            MetadataService(self.db).import_list(media_type, name)
            found = self.db.scalars(statement).all()
        label = name.replace("_", " ").capitalize()
        if not found and name == "popular":
            result = SearchService(self.db, self.user.id).search(
                SearchFilters(media_type=media_type, sort="popularity", page_size=40)
            )
            return {"title": label, "note": "Ordered by popularity in the local catalogue.",
                    "items": result["items"]}
        return {
            "title": label,
            "note": "" if found else "The configured providers do not offer this list.",
            "updated_at": found[0].fetched_at if found else None,
            "provider": found[0].provider if found else None,
            "items": recs.annotate([e.title_id for e in found]),
        }

    def related(self, title_id: int) -> dict:
        title = self.get(title_id)
        recs = self.recommendations
        rows = self.db.scalars(
            select(m.TitleRelation).where(m.TitleRelation.title_id == title.id)
            .order_by(m.TitleRelation.relation, m.TitleRelation.rank)
        ).all()
        from_provider = list(dict.fromkeys(r.related_title_id for r in rows))[:18]
        items = recs.similar(title.id)
        shown = {i["id"] for i in items[:12]}
        story = [
            i for i, _ in nearest_titles(self.db, recs.context().catalog, title.id, 30)
            if i not in shown
        ][:12]
        collection = None
        if title.movie and title.movie.collection_id:
            siblings = list(
                self.db.scalars(
                    select(m.Title.id)
                    .join(m.Movie, m.Movie.title_id == m.Title.id)
                    .where(m.Movie.collection_id == title.movie.collection_id,
                           m.Title.id != title.id)
                    .order_by(m.Title.release_date.asc().nulls_last())
                )
            )
            if siblings:
                collection = {"name": title.movie.collection_name,
                              "items": recs.annotate(siblings)}
        return {
            "items": items,
            "story_matches": recs.annotate(story),
            "provider_related": recs.annotate(from_provider),
            "collection": collection,
        }

    def streaming(self, title_id: int, country: str | None) -> dict:
        title = self.get(title_id)
        region = (country or self.user.profile.region).upper()[:2]
        rows = self.db.scalars(
            select(m.TitleStreaming)
            .where(m.TitleStreaming.title_id == title.id)
            .order_by(m.TitleStreaming.availability_type, m.TitleStreaming.provider_name)
        ).all()
        configured = get_providers().tmdb.is_configured()
        local = [r for r in rows if r.country == region]
        return {
            "country": region,
            "available_countries": sorted({r.country for r in rows}),
            "items": [
                {"provider": r.provider_name, "country": r.country,
                 "type": r.availability_type, "logo_url": r.logo_url, "link": r.link,
                 "source": r.source, "updated_at": r.updated_at}
                for r in local
            ],
            "status": "ok" if local else "no_data" if configured else "not_configured",
        }

    def person(self, person_id: int) -> dict:
        found = self.db.get(m.Person, person_id)
        if found is None:
            raise NotFoundError("Person not found.")
        roles: dict[int, list[str]] = {}
        for title_id, character in self.db.execute(
            select(m.TitleCast.title_id, m.TitleCast.character)
            .where(m.TitleCast.person_id == person_id)
        ):
            roles.setdefault(title_id, []).append(f"as {character}" if character else "Cast")
        for title_id, job in self.db.execute(
            select(m.TitleCrew.title_id, m.TitleCrew.job)
            .where(m.TitleCrew.person_id == person_id)
        ):
            roles.setdefault(title_id, []).append(job)
        titles = title_presenter.load_titles(self.db, list(roles))
        ordered = sorted(titles.values(), key=lambda t: -(t.release_year or 0))
        return {
            "id": found.id, "name": found.name, "profile_url": found.profile_url,
            "known_for": found.known_for,
            "titles": self.recommendations.annotate(
                [t.id for t in ordered], {i: {"roles": r} for i, r in roles.items()}
            ),
        }
