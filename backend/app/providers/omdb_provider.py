"""OMDb (optional): adds IMDb ratings to titles that have an IMDb id."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from app.core.config import get_settings
from app.providers.errors import ProviderNotConfigured
from app.providers.http_client import ProviderHttpClient


@dataclass
class OMDbRating:
    imdb_rating: float | None
    imdb_votes: int | None
    certification: str | None


class OMDbProvider:
    name = "omdb"
    label = "OMDb API"
    homepage = "https://www.omdbapi.com"
    media_types = ("movie", "tv")
    requires_key = True
    attribution = "Supplementary ratings from the OMDb API (CC BY-NC 4.0)."

    def __init__(self, client: ProviderHttpClient | None = None):
        settings = get_settings()
        self.client = client or ProviderHttpClient(
            "omdb", ["https://www.omdbapi.com"],
            secret_params={"apikey": settings.omdb_api_key}, rate_limit=(5, 1.0),
        )

    def is_configured(self) -> bool:
        return bool(get_settings().omdb_api_key)

    async def rating(self, imdb_id: str) -> OMDbRating | None:
        if not self.is_configured():
            raise ProviderNotConfigured("OMDb API key is not configured.")
        data = await self.client.get_json("/", {"i": imdb_id}, ttl=timedelta(days=7))
        if data.get("Response") != "True":
            return None

        def clean(value: str | None) -> str | None:
            return None if value in (None, "", "N/A") else value

        rating, votes = clean(data.get("imdbRating")), clean(data.get("imdbVotes"))
        return OMDbRating(
            float(rating) if rating else None,
            int(votes.replace(",", "")) if votes else None,
            clean(data.get("Rated")),
        )
