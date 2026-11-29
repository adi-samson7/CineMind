"""TVmaze: keyless TV metadata, licensed CC BY-SA. https://www.tvmaze.com/api"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

from app.core.config import get_settings
from app.providers.base import MetadataProvider
from app.providers.errors import ProviderNotFound
from app.providers.http_client import ProviderHttpClient
from app.providers.metadata_normalizer import (
    NormalizedCredit,
    NormalizedEpisode,
    NormalizedSeason,
    NormalizedTitle,
    language_code,
    parse_date,
    positive_int,
    strip_html,
)

# TVmaze pages hold 250 shows ordered by id; these early pages contain most
# long-established series, later ones add recent releases.
CATALOG_PAGES = (0, 1, 2, 3, 6, 10, 13, 17, 21, 27, 33, 40, 50, 60, 70, 80, 90)
EXCLUDED_TYPES = {"Talk Show", "News", "Game Show", "Award Show", "Sports", "Variety",
                  "Panel Show"}


class TVMazeProvider(MetadataProvider):
    name = "tvmaze"
    label = "TVmaze"
    homepage = "https://www.tvmaze.com"
    media_types = ("tv",)
    attribution = "TV data provided by TVmaze (tvmaze.com), licensed under CC BY-SA 4.0."

    def __init__(self, client: ProviderHttpClient | None = None):
        # Documented limit: at least 20 calls every 10 seconds per IP.
        self.client = client or ProviderHttpClient(
            "tvmaze", ["https://api.tvmaze.com"], rate_limit=(18, 10.0)
        )

    def is_configured(self) -> bool:
        return get_settings().tvmaze_enabled

    def _summary(self, show: dict) -> NormalizedTitle:
        image = show.get("image") or {}
        network = show.get("network") or show.get("webChannel") or {}
        country = (network.get("country") or {}).get("code")
        externals = show.get("externals") or {}
        genres = list(show.get("genres") or [])
        if show.get("type") in ("Animation", "Documentary", "Reality"):
            genres.append(show["type"])
        runtime = positive_int(show.get("runtime") or show.get("averageRuntime"))
        ids = {"tvmaze": str(show["id"])}
        if externals.get("imdb"):
            ids["imdb"] = externals["imdb"]
        rating = (show.get("rating") or {}).get("average")
        return NormalizedTitle(
            media_type="tv",
            provider="tvmaze",
            external_id=str(show["id"]),
            title=show.get("name") or "",
            overview=strip_html(show.get("summary")),
            original_language=language_code(show.get("language")),
            release_date=parse_date(show.get("premiered")),
            last_air_date=parse_date(show.get("ended")),
            runtime=runtime,
            episode_runtime=runtime,
            popularity=float(show.get("weight") or 0),
            popularity_source="tvmaze_weight",
            vote_average=rating,
            rating_source="tvmaze" if rating is not None else None,
            poster_url=image.get("original") or image.get("medium"),
            status=show.get("status"),
            homepage=show.get("officialSite"),
            genres=genres,
            countries=[country] if country else [],
            networks=[(network["name"], None)] if network.get("name") else [],
            external_ids=ids,
            series_type=show.get("type"),
            in_production=show.get("status") in ("Running", "In Development"),
        )

    async def catalog_page(self, page: int) -> list[NormalizedTitle]:
        try:
            shows = await self.client.get_json("/shows", {"page": page}, ttl=timedelta(days=3))
        except ProviderNotFound:
            return []
        return [self._summary(s) for s in shows if s.get("type") not in EXCLUDED_TYPES]

    async def popular_catalog(self, limit: int) -> list[NormalizedTitle]:
        """Most significant shows across catalogue pages (weight, then rating)."""
        pages = CATALOG_PAGES[: max(3, min(len(CATALOG_PAGES), limit // 25 + 2))]
        results = await asyncio.gather(*(self.catalog_page(p) for p in pages))
        shows = [s for batch in results for s in batch if s.overview and s.vote_average]
        shows.sort(key=lambda s: (s.popularity or 0) + 6 * (s.vote_average or 0), reverse=True)
        return shows[:limit]

    async def list_titles(self, media_type, list_name, page=1):
        if media_type != "tv":
            return []
        if list_name in ("on_the_air", "airing_today", "upcoming"):
            return await self._schedule(list_name)
        shows = await self.popular_catalog(200)
        if list_name == "top_rated":
            shows = sorted(shows, key=lambda s: s.vote_average or 0, reverse=True)
        elif list_name == "trending":
            return []  # TVmaze exposes no trending signal; do not invent one.
        start = (page - 1) * 20
        return shows[start : start + 20]

    async def _schedule(self, list_name: str) -> list[NormalizedTitle]:
        today = date.today()
        offsets = {"airing_today": [0], "on_the_air": range(0, 4), "upcoming": range(1, 15)}
        days = [today + timedelta(days=o) for o in offsets[list_name]]
        responses = await asyncio.gather(
            *(
                self.client.get_json(path, {"date": d.isoformat(), **extra},
                                     ttl=timedelta(hours=12))
                for d in days
                for path, extra in (("/schedule", {"country": "US"}), ("/schedule/web", {}))
            )
        )
        found: dict[str, NormalizedTitle] = {}
        for episodes in responses:
            for episode in episodes:
                show = episode.get("show") or (episode.get("_embedded") or {}).get("show")
                if not show or show.get("type") in EXCLUDED_TYPES:
                    continue
                if list_name == "upcoming" and not (
                    episode.get("season") == 1 and episode.get("number") == 1
                ):
                    continue
                summary = self._summary(show)
                if summary.overview:
                    found[summary.external_id] = summary
        return sorted(found.values(), key=lambda s: s.popularity or 0, reverse=True)[:40]

    async def search(self, query, media_type):
        if media_type != "tv":
            return []
        data = await self.client.get_json("/search/shows", {"q": query}, ttl=timedelta(days=1))
        return [self._summary(item["show"]) for item in data]

    async def lookup_imdb(self, imdb_id: str) -> str | None:
        try:
            show = await self.client.get_json("/lookup/shows", {"imdb": imdb_id},
                                              ttl=timedelta(days=30))
        except ProviderNotFound:
            return None
        return str(show["id"]) if show else None

    async def details(self, media_type, external_id, *, force_refresh=False):
        data = await self.client.get_json(
            f"/shows/{int(external_id)}",
            {"embed[]": ["cast", "crew", "seasons", "episodes", "images"]},
            ttl=timedelta(hours=get_settings().cache_ttl_detail_hours),
            force_refresh=force_refresh,
        )
        title = self._summary(data)
        title.detail_level = "full"
        embedded = data.get("_embedded") or {}
        for order, item in enumerate(embedded.get("cast", [])[:20]):
            person, character = item["person"], item.get("character") or {}
            title.cast.append(
                NormalizedCredit(
                    str(person["id"]), person["name"],
                    (person.get("image") or {}).get("medium"), "Acting",
                    character.get("name", ""), order,
                )
            )
        for item in embedded.get("crew", []):
            job = item.get("type", "")
            if job in ("Creator", "Executive Producer", "Producer", "Developer"):
                person = item["person"]
                title.crew.append(
                    NormalizedCredit(
                        str(person["id"]), person["name"],
                        (person.get("image") or {}).get("medium"),
                        job="Creator" if job in ("Creator", "Developer") else job,
                        department="Production",
                    )
                )
        backgrounds = [i for i in embedded.get("images", []) if i.get("type") == "background"]
        if backgrounds:
            best = next((b for b in backgrounds if b.get("main")), backgrounds[0])
            title.backdrop_url = best["resolutions"]["original"]["url"]
        title.seasons = self._seasons(embedded)
        regular = [s for s in title.seasons if s.season_number > 0 and s.episodes]
        title.number_of_seasons = len(regular) or None
        title.number_of_episodes = sum(len(s.episodes) for s in regular) or None
        today = date.today()
        aired = [e.air_date for s in regular for e in s.episodes if e.air_date]
        title.last_air_date = max((d for d in aired if d <= today), default=title.last_air_date)
        title.next_episode_date = min((d for d in aired if d > today), default=None)
        return title

    def _seasons(self, embedded: dict) -> list[NormalizedSeason]:
        by_number: dict[int, NormalizedSeason] = {}
        for season in embedded.get("seasons", []):
            by_number[season["number"]] = NormalizedSeason(
                season_number=season["number"],
                name=season.get("name") or f"Season {season['number']}",
                overview=strip_html(season.get("summary")),
                air_date=parse_date(season.get("premiereDate")),
                episode_count=season.get("episodeOrder"),
                poster_url=(season.get("image") or {}).get("medium"),
            )
        for episode in embedded.get("episodes", []):
            if episode.get("number") is None:  # specials
                continue
            number = episode["season"]
            season = by_number.setdefault(number, NormalizedSeason(number, f"Season {number}"))
            season.episodes.append(
                NormalizedEpisode(
                    number, episode["number"], episode.get("name") or "",
                    strip_html(episode.get("summary")), parse_date(episode.get("airdate")),
                    positive_int(episode.get("runtime")),
                    (episode.get("image") or {}).get("medium"),
                    (episode.get("rating") or {}).get("average"),
                )
            )
        for season in by_number.values():
            if season.episodes:
                season.episode_count = len(season.episodes)
        return sorted(by_number.values(), key=lambda s: s.season_number)

    async def season(self, external_id, season_number):
        details = await self.details("tv", external_id)
        return next((s for s in details.seasons if s.season_number == season_number), None)
