"""Stores normalised provider data and keeps it fresh.

External calls happen only after the current transaction is committed, so the
response cache (a separate connection) never waits on our own write lock.
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from collections.abc import Awaitable, Callable
from datetime import date, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.base import utcnow
from app.models.infra import ProviderSyncLog
from app.models.metadata import (
    Episode,
    Genre,
    Keyword,
    Movie,
    Network,
    Person,
    ProductionCompany,
    Season,
    Title,
    TitleCast,
    TitleCountry,
    TitleCrew,
    TitleExternalId,
    TitleListEntry,
    TitleRelation,
    TitleStreaming,
    TitleVideo,
    TVShow,
)
from app.providers.errors import ProviderError
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    NormalizedCredit,
    NormalizedSeason,
    NormalizedTitle,
    canonical_genres,
    search_key,
    slugify,
)
from app.providers.provider_factory import PROVIDER_PRIORITY, ProviderFactory, get_providers
from app.providers.runner import run_async
from app.services.review_ingestion import ingest_reviews

logger = logging.getLogger(__name__)
_write_lock = threading.RLock()

SCALAR_FIELDS = (
    "title", "original_title", "overview", "tagline", "original_language", "release_date",
    "runtime", "vote_average", "vote_count", "rating_source", "imdb_rating", "imdb_votes",
    "poster_url", "backdrop_url", "certification", "status", "homepage",
)
FIELD_ALIASES = {"runtime": "runtime_minutes"}


async def gather_limited(
    factories: list[Callable[[], Awaitable]], limit: int = 8
) -> list[object]:
    """Run coroutines with bounded concurrency; failures are returned, not raised."""
    semaphore = asyncio.Semaphore(limit)

    async def run(factory):
        async with semaphore:
            try:
                return await factory()
            except ProviderError as exc:
                return exc

    return await asyncio.gather(*(run(f) for f in factories))


class MetadataService:
    def __init__(self, db: Session, providers: ProviderFactory | None = None):
        self.db = db
        self.providers = providers or get_providers()
        self._cache: dict[tuple, object] = {}

    # -- lookups ---------------------------------------------------------------

    def _get_or_create(self, model, lookup: dict, defaults: dict | None = None):
        key = (model.__name__, tuple(sorted(lookup.items())))
        row = self._cache.get(key)
        if row is None:
            row = self.db.scalar(select(model).filter_by(**lookup))
        if row is None:
            row = model(**lookup, **(defaults or {}))
            self.db.add(row)
            self.db.flush()
        self._cache[key] = row
        return row

    def find_existing(self, item: NormalizedTitle) -> Title | None:
        ids = {item.provider: item.external_id, **item.external_ids}
        for provider, external_id in ids.items():
            title_id = self.db.scalar(
                select(TitleExternalId.title_id).filter_by(
                    provider=provider, media_type=item.media_type, external_id=external_id
                )
            )
            if title_id:
                return self.db.get(Title, title_id)
        if not item.release_date:
            return None
        candidates = self.db.scalars(
            select(Title).filter_by(
                media_type=item.media_type,
                search_title=search_key(item.title),
                release_year=item.release_date.year,
            )
        ).all()
        for candidate in candidates:
            known = {e.provider: e.external_id for e in candidate.external_ids}
            # Same name and year but a different id at the same provider: distinct works.
            if all(known.get(p, i) == i for p, i in ids.items()):
                return candidate
        return None

    # -- upsert ----------------------------------------------------------------

    def upsert(self, item: NormalizedTitle, *, with_relations: bool = True) -> Title | None:
        if not item.title.strip():
            return None
        title = self.find_existing(item)
        created = title is None
        if title is None:
            title = Title(
                media_type=item.media_type, title=item.title[:500],
                primary_provider=item.provider,
            )
            self.db.add(title)
        incoming = PROVIDER_PRIORITY.get(item.provider, 0)
        overwrite = created or incoming >= PROVIDER_PRIORITY.get(title.primary_provider, 0)

        for name in SCALAR_FIELDS:
            value = getattr(item, name)
            column = FIELD_ALIASES.get(name, name)
            if value is None or value == "":
                continue
            if overwrite or getattr(title, column) in (None, ""):
                setattr(title, column, value)
        if item.popularity is not None and (overwrite or not title.popularity):
            title.popularity = item.popularity
            title.popularity_source = item.popularity_source
        if overwrite:
            title.primary_provider = item.provider
        title.search_title = search_key(title.title)
        title.release_year = title.release_date.year if title.release_date else None
        self.db.flush()

        self._external_ids(title, item)
        self._genres(title, item, overwrite)
        if item.countries and (overwrite or not title.countries):
            wanted = list(dict.fromkeys(c.upper()[:8] for c in item.countries))
            existing = {c.country_code: c for c in title.countries}
            title.countries = [existing.get(c) or TitleCountry(country_code=c) for c in wanted]
        self._subtype(title, item, overwrite)
        if item.keywords and (overwrite or not title.keywords):
            names = dict.fromkeys(k.strip().lower()[:150] for k in item.keywords if k.strip())
            title.keywords = [self._get_or_create(Keyword, {"name": n}) for n in names]
        if item.cast and (overwrite or not title.cast):
            self._replace_cast(title, item)
        if item.crew and (overwrite or not title.crew):
            self._replace_crew(title, item)
        self._companies_networks(title, item, overwrite)
        self._videos(title, item)
        if item.seasons:
            self.upsert_seasons(title, item.seasons)
        if item.reviews:
            ingest_reviews(self.db, title.id, item.reviews)
        if item.streaming:
            self._streaming(title, item)
        if item.detail_level == "full":
            title.detail_level = "full"
            title.details_fetched_at = utcnow()
        title.updated_at = utcnow()  # when provider data was last seen (retention limits)
        self.db.flush()
        if with_relations:
            for relation, others in (("similar", item.similar), ("recommended", item.recommended)):
                if others:
                    self._relations(title, relation, others)
        return title

    def upsert_many(self, items: list[NormalizedTitle], batch: int = 25) -> list[Title]:
        stored: list[Title] = []
        for start in range(0, len(items), batch):
            with _write_lock:
                for item in items[start : start + batch]:
                    title = self.upsert(item)
                    if title:
                        stored.append(title)
                self.db.commit()
        return stored

    def _external_ids(self, title: Title, item: NormalizedTitle) -> None:
        known = {e.provider: e for e in title.external_ids}
        for provider, external_id in {item.provider: item.external_id,
                                      **item.external_ids}.items():
            if provider in known:
                continue
            taken = self.db.scalar(
                select(TitleExternalId).filter_by(
                    provider=provider, media_type=title.media_type, external_id=external_id
                )
            )
            if taken is None:
                row = TitleExternalId(
                    provider=provider, media_type=title.media_type, external_id=external_id
                )
                title.external_ids.append(row)
                known[provider] = row

    def _genres(self, title: Title, item: NormalizedTitle, overwrite: bool) -> None:
        if not item.genres or (title.genres and not overwrite):
            return
        genres: dict[str, Genre] = {}
        for name in item.genres:
            slug = slugify(name)
            if not slug or slug in genres:
                continue
            genres[slug] = self._get_or_create(
                Genre,
                {"slug": slug, "media_type": title.media_type},
                {"name": CANONICAL_GENRES.get(slug, name), "canonical": canonical_genres(name)},
            )
        title.genres = list(genres.values())

    def _subtype(self, title: Title, item: NormalizedTitle, overwrite: bool) -> None:
        if title.media_type == "movie":
            if title.movie is None:
                title.movie = Movie()
            target, fields = title.movie, ("budget", "revenue", "collection_id", "collection_name")
        else:
            if title.tv_show is None:
                title.tv_show = TVShow()
            target = title.tv_show
            fields = ("last_air_date", "next_episode_date", "number_of_seasons",
                      "number_of_episodes", "episode_runtime", "in_production", "series_type")
        for name in fields:
            value = getattr(item, name)
            if value is not None and (overwrite or getattr(target, name) is None):
                setattr(target, name, value)

    def _person(self, provider: str, credit: NormalizedCredit) -> Person:
        person = self._get_or_create(
            Person,
            {"provider": provider, "provider_person_id": credit.person_id},
            {"name": credit.name[:300]},
        )
        person.name = credit.name[:300]
        person.profile_url = credit.profile_url or person.profile_url
        person.known_for = credit.known_for or person.known_for
        return person

    def _replace_cast(self, title: Title, item: NormalizedTitle) -> None:
        title.cast.clear()
        self.db.flush()
        seen = set()
        for credit in item.cast:
            person = self._person(item.provider, credit)
            key = (person.id, credit.character[:300])
            if key not in seen:
                seen.add(key)
                title.cast.append(
                    TitleCast(person=person, character=key[1], cast_order=credit.order)
                )

    def _replace_crew(self, title: Title, item: NormalizedTitle) -> None:
        title.crew.clear()
        self.db.flush()
        seen = set()
        for credit in item.crew:
            person = self._person(item.provider, credit)
            key = (person.id, credit.job)
            if key not in seen:
                seen.add(key)
                title.crew.append(
                    TitleCrew(person=person, job=credit.job, department=credit.department)
                )

    def _companies_networks(self, title: Title, item: NormalizedTitle, overwrite: bool) -> None:
        if item.companies and (overwrite or not title.companies):
            companies = {}
            for company in item.companies:
                row = self._get_or_create(
                    ProductionCompany,
                    {"provider": item.provider, "provider_company_id": company.company_id},
                    {"name": company.name[:300], "logo_url": company.logo_url,
                     "origin_country": company.origin_country},
                )
                companies[row.id] = row
            title.companies = list(companies.values())
        if item.networks and (overwrite or not title.networks):
            networks = {}
            for name, logo in item.networks:
                row = self._get_or_create(Network, {"name": name[:200]}, {"logo_url": logo})
                networks[row.id] = row
            title.networks = list(networks.values())

    def _videos(self, title: Title, item: NormalizedTitle) -> None:
        known = {(v.site, v.key) for v in title.videos}
        for video in item.videos:
            if (video.site, video.key) not in known:
                known.add((video.site, video.key))
                title.videos.append(
                    TitleVideo(
                        site=video.site, key=video.key, name=video.name[:300],
                        video_type=video.video_type, official=video.official,
                    )
                )

    def upsert_seasons(self, title: Title, seasons: list[NormalizedSeason]) -> None:
        existing = {s.season_number: s for s in title.seasons}
        for data in seasons:
            season = existing.get(data.season_number)
            if season is None:
                season = Season(season_number=data.season_number)
                title.seasons.append(season)
                existing[data.season_number] = season
            season.name = (data.name or season.name or "")[:300]
            season.overview = data.overview or season.overview or ""
            season.air_date = data.air_date or season.air_date
            season.episode_count = data.episode_count or season.episode_count
            season.poster_url = data.poster_url or season.poster_url
            if data.episodes:
                self.db.flush()
                episodes = {e.episode_number: e for e in season.episodes}
                for item in data.episodes:
                    episode = episodes.get(item.episode_number)
                    if episode is None:
                        episode = Episode(
                            title_id=title.id, season_number=data.season_number,
                            episode_number=item.episode_number,
                        )
                        season.episodes.append(episode)
                        episodes[item.episode_number] = episode
                    episode.name = item.name[:500]
                    episode.overview = item.overview
                    episode.air_date = item.air_date
                    episode.runtime_minutes = item.runtime
                    episode.still_url = item.still_url
                    episode.vote_average = item.vote_average
                season.episodes_fetched_at = utcnow()

    def _streaming(self, title: Title, item: NormalizedTitle) -> None:
        self.db.execute(delete(TitleStreaming).where(TitleStreaming.title_id == title.id))
        seen = set()
        for entry in item.streaming:
            key = (entry.country, entry.provider_name, entry.availability_type)
            if key not in seen:
                seen.add(key)
                self.db.add(
                    TitleStreaming(
                        title_id=title.id, country=entry.country,
                        provider_name=entry.provider_name,
                        availability_type=entry.availability_type,
                        logo_url=entry.logo_url, link=entry.link, source=entry.source,
                    )
                )

    def _relations(self, title: Title, relation: str, others: list[NormalizedTitle]) -> None:
        self.db.execute(
            delete(TitleRelation).where(
                TitleRelation.title_id == title.id, TitleRelation.relation == relation
            )
        )
        seen = {title.id}
        for rank, other in enumerate(others):
            related = self.upsert(other, with_relations=False)
            if related and related.id not in seen:
                seen.add(related.id)
                self.db.add(
                    TitleRelation(
                        title_id=title.id, related_title_id=related.id,
                        relation=relation, rank=rank,
                    )
                )
        self.db.flush()

    # -- synchronisation --------------------------------------------------------

    def _log(self, provider: str, operation: str, status: str, items: int,
             message: str, started: float) -> None:
        self.db.add(
            ProviderSyncLog(
                provider=provider, operation=operation, status=status, items=items,
                message=message[:1000], duration_ms=int((time.monotonic() - started) * 1000),
            )
        )
        self.db.commit()

    def import_list(self, media_type: str, list_name: str, pages: int = 1) -> int:
        """Fetch a provider list and remember its ranking. Returns items stored."""
        for provider in self.providers.for_media(media_type):
            started = time.monotonic()
            operation = f"list:{media_type}:{list_name}"
            self.db.commit()
            try:
                items: list[NormalizedTitle] = []
                for page in range(1, pages + 1):
                    items += run_async(provider.list_titles(media_type, list_name, page), 180)
            except (ProviderError, TimeoutError) as exc:
                self._log(provider.name, operation, "failed", 0, str(exc), started)
                continue
            if not items:
                continue
            titles = self.upsert_many(items)
            key = f"{media_type}:{list_name}"
            with _write_lock:
                self.db.execute(delete(TitleListEntry).where(TitleListEntry.list_key == key))
                for rank, title_id in enumerate(dict.fromkeys(t.id for t in titles)):
                    self.db.add(
                        TitleListEntry(
                            list_key=key, title_id=title_id, rank=rank, provider=provider.name
                        )
                    )
                self.db.commit()
            self._log(provider.name, operation, "success", len(titles), "", started)
            return len(titles)
        return 0

    def external_id(self, title: Title, provider: str) -> str | None:
        return next((e.external_id for e in title.external_ids if e.provider == provider), None)

    def _resolve_id(self, title: Title, provider) -> str | None:
        external = self.external_id(title, provider.name)
        if external:
            return external
        imdb = self.external_id(title, "imdb")
        if not imdb:
            return None
        if provider.name == "tmdb":
            return run_async(provider.find_by_imdb(title.media_type, imdb), 60)
        if provider.name == "tvmaze":
            return run_async(provider.lookup_imdb(imdb), 60)
        return None

    def needs_details(self, title: Title) -> bool:
        if title.detail_level != "full" or title.details_fetched_at is None:
            return True
        primary = self.providers.primary(title.media_type)
        # Upgrade keyless records once a higher-priority provider is configured.
        if primary and PROVIDER_PRIORITY[primary.name] > PROVIDER_PRIORITY.get(
            title.primary_provider, 0
        ) and (self.external_id(title, primary.name) or self.external_id(title, "imdb")):
            return True
        ttl = timedelta(hours=get_settings().cache_ttl_detail_hours)
        return utcnow() - title.details_fetched_at > ttl

    def ensure_details(self, title: Title, *, force: bool = False) -> str | None:
        """Refresh a title when stale. Returns a user-facing warning on failure."""
        if not force and not self.needs_details(title):
            return None
        warning = None
        for provider in self.providers.for_media(title.media_type):
            self.db.commit()
            try:
                external = self._resolve_id(title, provider)
                if not external:
                    continue
                item = run_async(
                    provider.details(title.media_type, external, force_refresh=force), 90
                )
            except (ProviderError, TimeoutError) as exc:
                warning = (
                    f"{provider.label} could not be reached; showing saved information."
                )
                logger.warning("Detail refresh failed for %s: %s", title.id, exc)
                continue
            item.external_ids.setdefault(provider.name, external)
            with _write_lock:
                # Make sure the response lands on this row even if ids disagree.
                if not self.external_id(title, provider.name):
                    self._external_ids(title, item)
                    self.db.flush()
                self.upsert(item)
                self.db.commit()
            warning = None
            break
        self.enrich_ratings(title)
        return warning

    def enrich_ratings(self, title: Title) -> None:
        omdb = self.providers.omdb
        imdb = self.external_id(title, "imdb")
        if not omdb.is_configured() or not imdb or title.imdb_rating is not None:
            return
        self.db.commit()
        try:
            rating = run_async(omdb.rating(imdb), 45)
        except (ProviderError, TimeoutError) as exc:
            logger.warning("OMDb enrichment failed: %s", exc)
            return
        if rating:
            title.imdb_rating, title.imdb_votes = rating.imdb_rating, rating.imdb_votes
            title.certification = title.certification or rating.certification
            self.db.commit()

    def ensure_season(self, title: Title, season_number: int) -> Season | None:
        season = next((s for s in title.seasons if s.season_number == season_number), None)
        ttl = timedelta(hours=24)
        fresh = (
            season is not None
            and season.episodes_fetched_at is not None
            and (
                utcnow() - season.episodes_fetched_at < ttl
                or (title.status in ("Ended", "Canceled") and season.episodes)
            )
        )
        if fresh:
            return season
        for provider in self.providers.for_media("tv"):
            self.db.commit()
            try:
                external = self._resolve_id(title, provider)
                if not external:
                    continue
                data = run_async(provider.season(external, season_number), 90)
            except (ProviderError, TimeoutError) as exc:
                logger.warning("Season refresh failed for %s: %s", title.id, exc)
                continue
            if data:
                with _write_lock:
                    self.upsert_seasons(title, [data])
                    self.db.commit()
                break
        return next((s for s in title.seasons if s.season_number == season_number), None)

    def refresh_reviews(self, title: Title, pages: int = 3) -> int:
        tmdb = self.providers.tmdb
        external = self.external_id(title, "tmdb")
        if not tmdb.is_configured() or not external:
            return 0
        self.db.commit()
        reviews = []
        try:
            for page in range(1, pages + 1):
                batch = run_async(tmdb.reviews(title.media_type, external, page), 60)
                reviews += batch
                if len(batch) < 20:
                    break
        except (ProviderError, TimeoutError) as exc:
            logger.warning("Review refresh failed for %s: %s", title.id, exc)
        added = ingest_reviews(self.db, title.id, reviews)
        self.db.commit()
        return added

    def remote_search(self, query: str, media_type: str | None = None) -> tuple[list[Title], list[str]]:
        """On-demand fetching: search providers and store what they return."""
        titles: list[Title] = []
        warnings: list[str] = []
        for kind in ([media_type] if media_type else ["movie", "tv"]):
            for provider in self.providers.for_media(kind):
                self.db.commit()
                try:
                    items = run_async(provider.search(query, kind), 60)
                except (ProviderError, TimeoutError) as exc:
                    warnings.append(f"{provider.label} search is unavailable.")
                    logger.warning("Search failed: %s", exc)
                    continue
                titles += self.upsert_many(items[:12])
                break
        return titles, warnings

    # -- catalogue preload ------------------------------------------------------

    def preload(
        self, movies: int = 400, shows: int = 250,
        progress: Callable[[str], None] = logger.info,
    ) -> dict[str, int]:
        """Populate a starter catalogue from whichever providers are configured."""
        stats = {"movies": 0, "tv": 0, "lists": 0}
        if self.providers.tmdb.is_configured():
            self._preload_tmdb(movies, shows, stats, progress)
        if not stats["movies"] and self.providers.wikidata.is_configured() and movies:
            progress("Loading movies from Wikidata and Wikipedia (no TMDB data)...")
            stats["movies"] = self._guarded(
                "wikidata", "preload:movie",
                lambda: len(self.upsert_many(
                    run_async(self.providers.wikidata.popular_catalog(movies), 900)
                )),
            )
            stats["lists"] += int(bool(self.import_list("movie", "now_playing")))
        if not stats["tv"] and self.providers.tvmaze.is_configured() and shows:
            progress("Loading TV series from TVmaze...")
            stats["tv"] = self._guarded(
                "tvmaze", "preload:tv", lambda: self._preload_tvmaze(shows, progress)
            )
            for name in ("on_the_air", "upcoming"):
                stats["lists"] += int(bool(self.import_list("tv", name)))
        return stats

    def _guarded(self, provider: str, operation: str, action: Callable[[], int]) -> int:
        started = time.monotonic()
        try:
            count = action()
        except (ProviderError, TimeoutError) as exc:
            self.db.rollback()
            self._log(provider, operation, "failed", 0, str(exc), started)
            logger.warning("%s failed: %s", operation, exc)
            return 0
        self._log(provider, operation, "success", count, "", started)
        return count

    def _preload_tvmaze(self, shows: int, progress) -> int:
        provider = self.providers.tvmaze
        summaries = run_async(provider.popular_catalog(shows), 600)
        stored = 0
        for start in range(0, len(summaries), 25):
            chunk = summaries[start : start + 25]
            results = run_async(
                gather_limited(
                    [lambda s=s: provider.details("tv", s.external_id) for s in chunk], 6
                ),
                600,
            )
            items = [
                result if isinstance(result, NormalizedTitle) else summary
                for result, summary in zip(results, chunk, strict=True)
            ]
            stored += len(self.upsert_many(items))
            progress(f"  TV series stored: {stored}/{len(summaries)}")
        return stored

    def _preload_tmdb(self, movies: int, shows: int, stats: dict, progress) -> None:
        provider = self.providers.tmdb
        for media_type, target, key in (("movie", movies, "movies"), ("tv", shows, "tv")):
            if not target:
                continue
            progress(f"Loading {media_type} lists from TMDB...")
            lists = ["trending", "popular", "top_rated"]
            lists += ["now_playing", "upcoming"] if media_type == "movie" else [
                "on_the_air", "upcoming"]
            for name in lists:
                pages = 3 if name in ("popular", "top_rated") else 1
                stats["lists"] += int(bool(self.import_list(media_type, name, pages)))
            ids = list(
                self.db.scalars(
                    select(Title.id).where(
                        Title.media_type == media_type, Title.primary_provider == "tmdb"
                    )
                )
            )
            if not ids:
                continue  # TMDB unreachable: the keyless fallback runs instead.

            def international(kind=media_type):
                requests = [
                    lambda lang=lang: provider.discover(
                        kind,
                        {"with_original_language": lang, "sort_by": "vote_count.desc",
                         "vote_count.gte": 50, "primary_release_date.lte": date.today().isoformat()},
                    )
                    for lang in ("hi", "ko", "ja", "ta", "te", "ml", "fr", "es", "de")
                ]
                found = run_async(gather_limited(requests), 300)
                return len(self.upsert_many([i for b in found if isinstance(b, list) for i in b]))

            self._guarded("tmdb", f"discover:{media_type}", international)
            wanted = list(
                self.db.scalars(
                    select(Title)
                    .where(Title.media_type == media_type, Title.detail_level != "full",
                           Title.primary_provider == "tmdb")
                    .order_by(Title.vote_count.desc().nulls_last())
                    .limit(target)
                )
            )
            external = [e for e in (self.external_id(t, "tmdb") for t in wanted) if e]
            for start in range(0, len(external), 20):
                chunk = external[start : start + 20]
                self.db.commit()
                results = run_async(
                    gather_limited([lambda i=i, m=media_type: provider.details(m, i)
                                    for i in chunk], 8),
                    600,
                )
                stats[key] += len(
                    self.upsert_many([r for r in results if isinstance(r, NormalizedTitle)], 5)
                )
                progress(f"  {media_type} details stored: {stats[key]}/{len(external)}")
