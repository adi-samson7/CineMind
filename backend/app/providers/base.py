"""Interface implemented by every metadata provider."""

from __future__ import annotations

from abc import ABC, abstractmethod

from app.providers.http_client import ProviderHttpClient
from app.providers.metadata_normalizer import NormalizedReview, NormalizedSeason, NormalizedTitle


class MetadataProvider(ABC):
    name: str
    label: str
    media_types: tuple[str, ...] = ("movie", "tv")
    attribution: str = ""
    homepage: str = ""
    requires_key: bool = False
    client: ProviderHttpClient

    def is_configured(self) -> bool:
        return True

    @abstractmethod
    async def list_titles(
        self, media_type: str, list_name: str, page: int = 1
    ) -> list[NormalizedTitle]: ...

    @abstractmethod
    async def search(self, query: str, media_type: str) -> list[NormalizedTitle]: ...

    @abstractmethod
    async def details(
        self, media_type: str, external_id: str, *, force_refresh: bool = False
    ) -> NormalizedTitle: ...

    async def season(self, external_id: str, season_number: int) -> NormalizedSeason | None:
        return None

    async def reviews(
        self, media_type: str, external_id: str, page: int = 1
    ) -> list[NormalizedReview]:
        return []
