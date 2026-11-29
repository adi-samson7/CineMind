"""The Movie Database (primary provider). https://developer.themoviedb.org/docs"""

from __future__ import annotations

import contextlib
from datetime import date, datetime, timedelta

from app.core.config import get_settings
from app.providers.base import MetadataProvider
from app.providers.errors import ProviderNotConfigured, ProviderNotFound
from app.providers.http_client import ProviderHttpClient
from app.providers.metadata_normalizer import (
    NormalizedCompany,
    NormalizedCredit,
    NormalizedEpisode,
    NormalizedReview,
    NormalizedSeason,
    NormalizedStreaming,
    NormalizedTitle,
    NormalizedVideo,
    parse_date,
    positive_int,
)

LIST_PATHS = {
    ("movie", "popular"): "/movie/popular",
    ("movie", "trending"): "/trending/movie/week",
    ("movie", "upcoming"): "/movie/upcoming",
    ("movie", "now_playing"): "/movie/now_playing",
    ("movie", "top_rated"): "/movie/top_rated",
    ("tv", "popular"): "/tv/popular",
    ("tv", "trending"): "/trending/tv/week",
    ("tv", "top_rated"): "/tv/top_rated",
    ("tv", "on_the_air"): "/tv/on_the_air",
    ("tv", "airing_today"): "/tv/airing_today",
    ("tv", "upcoming"): "/discover/tv",
}
CREW_JOBS = {
    "Director", "Writer", "Screenplay", "Story", "Novel", "Producer", "Executive Producer",
    "Director of Photography", "Original Music Composer", "Creator",
}
AVAILABILITY = {"flatrate": "subscription", "free": "free", "ads": "free_with_ads",
                "rent": "rent", "buy": "buy"}


class TMDBProvider(MetadataProvider):
    name = "tmdb"
    label = "The Movie Database (TMDB)"
    homepage = "https://www.themoviedb.org"
    requires_key = True
    attribution = "This product uses the TMDB API but is not endorsed or certified by TMDB."

    def __init__(self, client: ProviderHttpClient | None = None):
        settings = get_settings()
        headers, secret = {}, {}
        if settings.tmdb_read_access_token:
            headers["Authorization"] = f"Bearer {settings.tmdb_read_access_token}"
        elif settings.tmdb_api_key:
            secret["api_key"] = settings.tmdb_api_key
        self.client = client or ProviderHttpClient(
            "tmdb", settings.tmdb_base_urls, headers=headers, secret_params=secret,
            rate_limit=(35, 1.0),
        )
        self._genres: dict[str, dict[int, str]] = {}

    def is_configured(self) -> bool:
        """Whether TMDB acts as a metadata provider (not needed for posters)."""
        return get_settings().tmdb_metadata_enabled

    async def _get(self, path: str, params: dict | None = None, **kwargs):
        if not get_settings().tmdb_configured:
            raise ProviderNotConfigured("TMDB API credentials are not configured.")
        return await self.client.get_json(path, params, **kwargs)

    def _image(self, path: str | None, size: str) -> str | None:
        return f"{get_settings().tmdb_image_base_url}/{size}{path}" if path else None

    async def genre_names(self, media_type: str) -> dict[int, str]:
        if media_type not in self._genres:
            data = await self._get(f"/genre/{media_type}/list", ttl=timedelta(days=30))
            self._genres[media_type] = {g["id"]: g["name"] for g in data.get("genres", [])}
        return self._genres[media_type]

    # -- summaries -------------------------------------------------------------

    def _summary(self, item: dict, media_type: str, genres: dict[int, str]) -> NormalizedTitle:
        name = item.get("title") or item.get("name") or ""
        released = parse_date(item.get("release_date") or item.get("first_air_date"))
        votes = item.get("vote_count") or 0
        return NormalizedTitle(
            media_type=media_type,
            provider="tmdb",
            external_id=str(item["id"]),
            title=name,
            original_title=item.get("original_title") or item.get("original_name"),
            overview=item.get("overview") or "",
            original_language=item.get("original_language"),
            release_date=released,
            popularity=item.get("popularity"),
            popularity_source="tmdb",
            vote_average=item.get("vote_average") if votes else None,
            vote_count=votes or None,
            rating_source="tmdb" if votes else None,
            poster_url=self._image(item.get("poster_path"), "w500"),
            backdrop_url=self._image(item.get("backdrop_path"), "w1280"),
            genres=[genres[g] for g in item.get("genre_ids", []) if g in genres],
            countries=item.get("origin_country") or [],
            external_ids={"tmdb": str(item["id"])},
        )

    async def _summaries(self, items: list[dict], media_type: str) -> list[NormalizedTitle]:
        genres = await self.genre_names(media_type)
        return [
            self._summary(i, media_type, genres)
            for i in items
            if i.get("id") and not i.get("adult")
        ]

    async def list_titles(self, media_type, list_name, page=1):
        path = LIST_PATHS.get((media_type, list_name))
        if not path:
            return []
        params: dict = {"page": page}
        if (media_type, list_name) == ("tv", "upcoming"):
            params |= {"first_air_date.gte": date.today().isoformat(), "sort_by": "popularity.desc"}
        if list_name in ("now_playing", "upcoming") and media_type == "movie":
            params["region"] = get_settings().default_region
        data = await self._get(path, params)
        return await self._summaries(data.get("results", []), media_type)

    async def discover(self, media_type: str, params: dict) -> list[NormalizedTitle]:
        data = await self._get(f"/discover/{media_type}", params)
        return await self._summaries(data.get("results", []), media_type)

    async def search(self, query, media_type):
        data = await self._get(f"/search/{media_type}", {"query": query, "include_adult": "false"})
        return await self._summaries(data.get("results", []), media_type)

    async def find_by_imdb(self, media_type: str, imdb_id: str) -> str | None:
        data = await self._get(f"/find/{imdb_id}", {"external_source": "imdb_id"})
        results = data.get(f"{media_type}_results") or []
        return str(results[0]["id"]) if results else None

    async def artwork(
        self, media_type: str, tmdb_id: str | None, imdb_id: str | None
    ) -> tuple[str | None, str | None]:
        """Poster and backdrop URLs only; no other TMDB content is returned."""
        found: dict | None = None
        if tmdb_id:
            try:
                found = await self._get(f"/{media_type}/{int(tmdb_id)}", ttl=timedelta(days=7))
            except ProviderNotFound:
                found = None
        if found is None and imdb_id:
            data = await self._get(
                f"/find/{imdb_id}", {"external_source": "imdb_id"}, ttl=timedelta(days=7)
            )
            results = data.get(f"{media_type}_results") or []
            found = results[0] if results else None
        if not found or found.get("adult"):
            return None, None
        return (
            self._image(found.get("poster_path"), "w500"),
            self._image(found.get("backdrop_path"), "w1280"),
        )

    # -- details ---------------------------------------------------------------

    async def details(self, media_type, external_id, *, force_refresh=False):
        credits = "credits" if media_type == "movie" else "aggregate_credits"
        ratings = "release_dates" if media_type == "movie" else "content_ratings"
        append = (
            f"{credits},keywords,videos,{ratings},recommendations,similar,reviews,"
            "external_ids,watch/providers"
        )
        data = await self._get(
            f"/{media_type}/{int(external_id)}",
            {"append_to_response": append},
            ttl=timedelta(hours=get_settings().cache_ttl_detail_hours),
            force_refresh=force_refresh,
        )
        return await self._detail(data, media_type, credits)

    async def _detail(self, data: dict, media_type: str, credits_key: str) -> NormalizedTitle:
        genres = {g["id"]: g["name"] for g in data.get("genres", [])}
        title = self._summary(
            {**data, "genre_ids": list(genres)}, media_type, genres
        )
        title.detail_level = "full"
        title.tagline = data.get("tagline") or None
        title.status = data.get("status")
        title.homepage = data.get("homepage") or None
        external = data.get("external_ids") or {}
        imdb_id = data.get("imdb_id") or external.get("imdb_id")
        if imdb_id:
            title.external_ids["imdb"] = imdb_id
        if external.get("wikidata_id"):
            title.external_ids["wikidata"] = external["wikidata_id"]
        countries = [c["iso_3166_1"] for c in data.get("production_countries", [])]
        title.countries = data.get("origin_country") or countries
        keywords = data.get("keywords") or {}
        title.keywords = [
            k["name"] for k in keywords.get("keywords", keywords.get("results", []))
        ]
        title.companies = [
            NormalizedCompany(
                str(c["id"]), c["name"], self._image(c.get("logo_path"), "w185"),
                c.get("origin_country") or None,
            )
            for c in data.get("production_companies", [])
        ]
        self._credits(title, data.get(credits_key) or {}, data.get("created_by") or [])
        title.videos = [
            NormalizedVideo(v["site"], v["key"], v.get("name", ""), v.get("type", ""),
                            bool(v.get("official")))
            for v in (data.get("videos") or {}).get("results", [])
            if v.get("site") in ("YouTube", "Vimeo") and v.get("key")
        ][:20]
        title.reviews = [
            self._review(r) for r in (data.get("reviews") or {}).get("results", [])
            if r.get("content")
        ]
        title.certification = self._certification(data, media_type)
        title.streaming = self._streaming(data.get("watch/providers") or {})
        title.similar = await self._summaries(
            (data.get("similar") or {}).get("results", [])[:20], media_type
        )
        title.recommended = await self._summaries(
            (data.get("recommendations") or {}).get("results", [])[:20], media_type
        )
        if media_type == "movie":
            title.runtime = positive_int(data.get("runtime"))
            title.budget = positive_int(data.get("budget"))
            title.revenue = positive_int(data.get("revenue"))
            collection = data.get("belongs_to_collection")
            if collection:
                title.collection_id = str(collection["id"])
                title.collection_name = collection.get("name")
        else:
            runtimes = data.get("episode_run_time") or []
            last = data.get("last_episode_to_air") or {}
            upcoming = data.get("next_episode_to_air") or {}
            title.episode_runtime = positive_int(
                runtimes[0] if runtimes else last.get("runtime")
            )
            title.runtime = title.episode_runtime
            title.last_air_date = parse_date(data.get("last_air_date"))
            title.next_episode_date = parse_date(upcoming.get("air_date"))
            title.number_of_seasons = positive_int(data.get("number_of_seasons"))
            title.number_of_episodes = positive_int(data.get("number_of_episodes"))
            title.in_production = data.get("in_production")
            title.series_type = data.get("type")
            title.networks = [
                (n["name"], self._image(n.get("logo_path"), "w185"))
                for n in data.get("networks", [])
            ]
            title.seasons = [
                NormalizedSeason(
                    season_number=s["season_number"],
                    name=s.get("name") or "",
                    overview=s.get("overview") or "",
                    air_date=parse_date(s.get("air_date")),
                    episode_count=s.get("episode_count"),
                    poster_url=self._image(s.get("poster_path"), "w342"),
                )
                for s in data.get("seasons", [])
            ]
        return title

    def _credits(self, title: NormalizedTitle, credits: dict, creators: list[dict]) -> None:
        for item in credits.get("cast", [])[:20]:
            roles = item.get("roles") or []
            character = item.get("character") or (roles[0].get("character") if roles else "")
            title.cast.append(
                NormalizedCredit(
                    str(item["id"]), item["name"],
                    self._image(item.get("profile_path"), "w185"),
                    item.get("known_for_department"), character or "",
                    item.get("order", 999),
                )
            )
        for item in credits.get("crew", []):
            jobs = [j["job"] for j in item.get("jobs", [])] or [item.get("job", "")]
            for job in jobs:
                if job in CREW_JOBS:
                    title.crew.append(
                        NormalizedCredit(
                            str(item["id"]), item["name"],
                            self._image(item.get("profile_path"), "w185"),
                            item.get("known_for_department"), job=job,
                            department=item.get("department", ""),
                        )
                    )
        for creator in creators:
            title.crew.append(
                NormalizedCredit(
                    str(creator["id"]), creator["name"],
                    self._image(creator.get("profile_path"), "w185"),
                    job="Creator", department="Writing",
                )
            )

    def _certification(self, data: dict, media_type: str) -> str | None:
        regions = [get_settings().default_region, "US"]
        if media_type == "movie":
            by_region = {
                r["iso_3166_1"]: next(
                    (d["certification"] for d in r["release_dates"] if d.get("certification")),
                    None,
                )
                for r in (data.get("release_dates") or {}).get("results", [])
            }
        else:
            by_region = {
                r["iso_3166_1"]: r.get("rating")
                for r in (data.get("content_ratings") or {}).get("results", [])
            }
        return next((by_region[r] for r in regions if by_region.get(r)), None)

    def _streaming(self, providers: dict) -> list[NormalizedStreaming]:
        """TMDB watch-provider data is supplied by JustWatch (attribution required)."""
        out = []
        for country, entry in (providers.get("results") or {}).items():
            for key, label in AVAILABILITY.items():
                for provider in entry.get(key, []):
                    out.append(
                        NormalizedStreaming(
                            country, provider["provider_name"], label, "JustWatch via TMDB",
                            self._image(provider.get("logo_path"), "w92"), entry.get("link"),
                        )
                    )
        return out

    def _review(self, item: dict) -> NormalizedReview:
        published = None
        if item.get("created_at"):
            with contextlib.suppress(ValueError):
                published = datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
        return NormalizedReview(
            source="tmdb",
            review_id=str(item["id"]),
            author=item.get("author") or "TMDB user",
            content=item["content"],
            url=item.get("url"),
            rating=(item.get("author_details") or {}).get("rating"),
            published_at=published,
        )

    async def season(self, external_id, season_number):
        try:
            data = await self._get(
                f"/tv/{int(external_id)}/season/{season_number}",
                ttl=timedelta(hours=24),
            )
        except ProviderNotFound:
            return None
        return NormalizedSeason(
            season_number=season_number,
            name=data.get("name") or "",
            overview=data.get("overview") or "",
            air_date=parse_date(data.get("air_date")),
            episode_count=len(data.get("episodes", [])),
            poster_url=self._image(data.get("poster_path"), "w342"),
            episodes=[
                NormalizedEpisode(
                    season_number, e["episode_number"], e.get("name") or "",
                    e.get("overview") or "", parse_date(e.get("air_date")),
                    positive_int(e.get("runtime")),
                    self._image(e.get("still_path"), "w300"),
                    e.get("vote_average") if e.get("vote_count") else None,
                )
                for e in data.get("episodes", [])
            ],
        )

    async def reviews(self, media_type, external_id, page=1):
        data = await self._get(
            f"/{media_type}/{int(external_id)}/reviews", {"page": page}, ttl=timedelta(hours=24)
        )
        return [self._review(r) for r in data.get("results", []) if r.get("content")]
