from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.config import get_settings
from app.database.base import utcnow
from app.models.metadata import Title, TitleArtwork
from app.providers.metadata_normalizer import NormalizedTitle
from app.providers.provider_factory import ProviderFactory, set_providers
from app.providers.tmdb_provider import TMDBProvider
from app.providers.wikidata_provider import _poster_url
from app.services.artwork_service import ArtworkService
from app.services.metadata_service import MetadataService
from app.services.retention import enforce_retention
from app.services.title_presenter import card_data
from app.tests.test_providers import client_for

OWN = "https://example.com/own.jpg"


def use_tmdb(monkeypatch, handler):
    monkeypatch.setattr(get_settings(), "tmdb_api_key", "test-key")
    factory = ProviderFactory()
    factory.tmdb = TMDBProvider(client_for(handler, "tmdb", max_retries=0))
    set_providers(factory)
    return factory


def add(db, name, external, media_type="movie", poster=None):
    MetadataService(db).upsert_many([NormalizedTitle(
        media_type=media_type, provider="wikidata" if media_type == "movie" else "tvmaze",
        external_id=name, title=name, overview="Original text.",
        release_date=date(2020, 1, 1), poster_url=poster, external_ids=external,
    )])
    db.commit()
    return db.scalar(select(Title).where(Title.title == name))


def handler(request):
    path = request.url.path
    if path.endswith("/movie/42"):
        return httpx.Response(200, json={
            "id": 42, "poster_path": "/m.jpg", "backdrop_path": "/b.jpg",
            "overview": "TMDB text", "vote_average": 9.0, "vote_count": 5,
        })
    if path.endswith("/find/tt0000007"):
        return httpx.Response(200, json={"tv_results": [{"id": 7, "poster_path": "/s.jpg"}]})
    return httpx.Response(404)


def test_posters_only_mode_takes_artwork_and_nothing_else(db, monkeypatch):
    factory = use_tmdb(monkeypatch, handler)
    assert not factory.tmdb.is_configured(), "TMDB is not a metadata provider by default"
    movie = add(db, "Film", {"wikidata": "Q1", "tmdb": "42"})
    show = add(db, "Show", {"imdb": "tt0000007"}, "tv", poster=OWN)

    stats = ArtworkService(db).sync_tmdb()
    assert stats == {"checked": 2, "posters": 2, "failed": 0}
    db.expire_all()
    assert card_data(movie)["poster_url"].endswith("/w500/m.jpg")
    assert movie.overview == "Original text." and movie.vote_average is None
    assert card_data(show)["poster_url"].endswith("/w500/s.jpg")
    assert show.poster_url == OWN, "the fallback is kept"
    assert ArtworkService(db).sync_tmdb()["checked"] == 0


def test_fallback_when_tmdb_has_nothing(db, monkeypatch):
    use_tmdb(monkeypatch, handler)
    show = add(db, "Unknown", {"imdb": "tt0000999"}, "tv", poster=OWN)
    # /find answers 404 in this mock, which is recorded as "no artwork".
    assert ArtworkService(db).sync_tmdb()["posters"] == 0
    db.expire_all()
    assert card_data(show)["poster_url"] == OWN


def test_outage_records_nothing(db, monkeypatch):
    use_tmdb(monkeypatch, lambda request: httpx.Response(503))
    add(db, "Film", {"tmdb": "42"})
    stats = ArtworkService(db).sync_tmdb()
    assert stats["failed"] == 1 and stats["checked"] == 0
    assert db.scalar(select(TitleArtwork)) is None


def test_expired_artwork_is_removed(db, monkeypatch):
    use_tmdb(monkeypatch, handler)
    add(db, "Film", {"tmdb": "42"})
    ArtworkService(db).sync_tmdb()
    db.scalar(select(TitleArtwork)).checked_at = utcnow() - timedelta(days=181)
    db.commit()
    enforce_retention(db)
    assert db.scalar(select(TitleArtwork)) is None


@pytest.mark.parametrize("claims, expected", [
    ({}, None),
    ({"P3383": [{"mainsnak": {"datavalue": {"value": "A poster.jpg"}}}]},
     "https://commons.wikimedia.org/wiki/Special:FilePath/A%20poster.jpg?width=500"),
])
def test_wikidata_poster(claims, expected):
    assert _poster_url({"claims": claims}) == expected
