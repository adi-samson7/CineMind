"""Chooses providers by configuration; the app never depends on a single one."""

from __future__ import annotations

from app.core.config import get_settings
from app.providers.base import MetadataProvider
from app.providers.omdb_provider import OMDbProvider
from app.providers.tmdb_provider import TMDBProvider
from app.providers.tvmaze_provider import TVMazeProvider
from app.providers.wikidata_provider import WikidataProvider

# Higher values win when two providers describe the same title.
PROVIDER_PRIORITY = {"tmdb": 3, "tvmaze": 2, "wikidata": 1, "omdb": 0, "kaggle": 0}


class ProviderFactory:
    def __init__(self) -> None:
        self.tmdb = TMDBProvider()
        self.tvmaze = TVMazeProvider()
        self.wikidata = WikidataProvider()
        self.omdb = OMDbProvider()

    def get(self, name: str) -> MetadataProvider | None:
        provider = getattr(self, name, None)
        return provider if isinstance(provider, MetadataProvider) else None

    def for_media(self, media_type: str) -> list[MetadataProvider]:
        """Configured providers for a media type, best first."""
        fallback = self.wikidata if media_type == "movie" else self.tvmaze
        return [p for p in (self.tmdb, fallback) if p.is_configured()]

    def primary(self, media_type: str) -> MetadataProvider | None:
        providers = self.for_media(media_type)
        return providers[0] if providers else None

    def status(self) -> list[dict]:
        out = []
        for provider in (self.tmdb, self.tvmaze, self.wikidata, self.omdb):
            client = provider.client
            label, configured = provider.label, provider.is_configured()
            if provider is self.tmdb and not configured and get_settings().tmdb_configured:
                label, configured = f"{label} (posters only)", True
            out.append(
                {
                    "name": provider.name,
                    "label": label,
                    "configured": configured,
                    "requires_key": getattr(provider, "requires_key", False),
                    "media_types": list(provider.media_types),
                    "attribution": provider.attribution,
                    "homepage": provider.homepage,
                    "last_error": client.last_error,
                    "last_success_at": client.last_success_at,
                    "served_from_stale_cache": client.served_stale,
                }
            )
        return out


_factory: ProviderFactory | None = None


def get_providers() -> ProviderFactory:
    global _factory
    if _factory is None:
        _factory = ProviderFactory()
    return _factory


def set_providers(factory: ProviderFactory | None) -> None:
    """Replace the factory (tests inject providers with mocked transports)."""
    global _factory
    _factory = factory
