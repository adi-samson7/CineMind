"""Providers are exercised through mocked HTTP transports (no network access)."""

from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.models.infra import ApiCacheEntry, ProviderSyncLog
from app.models.metadata import Title
from app.providers.errors import ProviderAuthError, ProviderNotFound, ProviderUnavailable
from app.providers.http_client import ProviderHttpClient
from app.providers.metadata_normalizer import NormalizedTitle, canonical_genres, language_code
from app.providers.provider_factory import ProviderFactory, set_providers
from app.providers.runner import run_async
from app.providers.tmdb_provider import TMDBProvider
from app.providers.tvmaze_provider import TVMazeProvider
from app.providers.wikidata_provider import WikidataProvider, genre_terms
from app.services.metadata_service import MetadataService


def client_for(handler, name="test", hosts=("https://a.example",), **kwargs):
    kwargs.setdefault("backoff_base", 0.001)
    return ProviderHttpClient(
        name, list(hosts), transport=httpx.MockTransport(handler), **kwargs
    )


def test_retries_then_succeeds_and_caches():
    calls = []

    def handler(request):
        calls.append(request.url)
        return httpx.Response(500) if len(calls) < 3 else httpx.Response(200, json={"ok": 1})

    client = client_for(handler)
    assert run_async(client.get_json("/thing", {"page": 1})) == {"ok": 1}
    assert run_async(client.get_json("/thing", {"page": 1})) == {"ok": 1}
    assert len(calls) == 3, "second call is served from the cache"
    assert run_async(client.get_json("/thing", {"page": 1}, force_refresh=True)) == {"ok": 1}
    assert len(calls) == 4


def test_host_failover_is_sticky():
    hosts = []

    def handler(request):
        hosts.append(request.url.host)
        if request.url.host == "blocked.example":
            raise httpx.ConnectError("tls handshake failed")
        return httpx.Response(200, json={"host": request.url.host})

    client = client_for(handler, hosts=("https://blocked.example", "https://open.example"))
    assert run_async(client.get_json("/a"))["host"] == "open.example"
    run_async(client.get_json("/b"))
    assert hosts == ["blocked.example", "open.example", "open.example"]


def test_secrets_never_reach_cache_or_logs(db, caplog):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={})

    client = client_for(handler, secret_params={"api_key": "SUPERSECRET"})
    run_async(client.get_json("/x", {"q": "1"}))
    assert "SUPERSECRET" in seen[0]
    row = db.scalar(select(ApiCacheEntry))
    assert "SUPERSECRET" not in row.url + row.cache_key + row.payload
    assert "SUPERSECRET" not in caplog.text


def test_stale_cache_served_when_provider_is_down():
    state = {"up": True}

    def handler(request):
        return httpx.Response(200, json={"v": 1}) if state["up"] else httpx.Response(503)

    client = client_for(handler, max_retries=1)
    run_async(client.get_json("/y", ttl=timedelta(seconds=-1)))
    state["up"] = False
    assert run_async(client.get_json("/y")) == {"v": 1}
    assert client.served_stale == 1
    client.reset_circuit()
    with pytest.raises(ProviderUnavailable):
        run_async(client.get_json("/never-cached"))


def test_client_errors_are_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(404 if "missing" in request.url.path else 401)

    client = client_for(handler)
    with pytest.raises(ProviderNotFound):
        run_async(client.get_json("/missing"))
    with pytest.raises(ProviderAuthError):
        run_async(client.get_json("/denied"))
    assert len(calls) == 2


def test_rate_limit_response_is_retried():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=[1])

    assert run_async(client_for(handler).get_json("/z")) == [1]


def test_normalizer_vocabulary():
    assert canonical_genres("Sci-Fi & Fantasy") == ["science-fiction", "fantasy"]
    assert canonical_genres("Action & Adventure") == ["action", "adventure"]
    assert canonical_genres("Medical") == []
    assert language_code("Korean") == "ko" and language_code("hi") == "hi"
    assert genre_terms("psychological thriller film") == (["thriller"], "psychological thriller")
    assert genre_terms("science fiction film")[0] == ["science-fiction"]


TMDB_MOVIE = {
    "id": 42, "title": "Mock Movie", "original_title": "Mock Movie", "overview": "Overview.",
    "release_date": "2020-05-01", "vote_average": 7.5, "vote_count": 100, "popularity": 12.5,
    "poster_path": "/p.jpg", "backdrop_path": "/b.jpg", "original_language": "en",
    "runtime": 121, "status": "Released", "tagline": "Tag", "budget": 10, "revenue": 0,
    "genres": [{"id": 878, "name": "Science Fiction"}],
    "production_countries": [{"iso_3166_1": "US"}],
    "production_companies": [{"id": 1, "name": "Studio", "logo_path": None}],
    "keywords": {"keywords": [{"id": 1, "name": "time travel"}]},
    "credits": {
        "cast": [{"id": 7, "name": "Actor", "character": "Hero", "order": 0}],
        "crew": [{"id": 8, "name": "Maker", "job": "Director", "department": "Directing"},
                 {"id": 9, "name": "Gaffer", "job": "Gaffer", "department": "Lighting"}],
    },
    "videos": {"results": [{"site": "YouTube", "key": "abc", "type": "Trailer",
                            "official": True, "name": "Trailer"}]},
    "release_dates": {"results": [{"iso_3166_1": "IN",
                                   "release_dates": [{"certification": "UA"}]}]},
    "external_ids": {"imdb_id": "tt0000042"},
    "reviews": {"results": [{"id": "r1", "author": "A", "content": "A great film indeed.",
                             "created_at": "2020-06-01T10:00:00.000Z",
                             "author_details": {"rating": 8}}]},
    "similar": {"results": [{"id": 43, "title": "Other", "genre_ids": [878]}]},
    "recommendations": {"results": []},
    "watch/providers": {"results": {"IN": {"link": "https://example.com/w",
                                           "flatrate": [{"provider_name": "StreamCo"}]}}},
}


def tmdb_handler(request):
    path = request.url.path
    if path.endswith("/genre/movie/list"):
        return httpx.Response(200, json={"genres": [{"id": 878, "name": "Science Fiction"}]})
    if path.endswith("/movie/42"):
        return httpx.Response(200, json=TMDB_MOVIE)
    if path.endswith("/movie/popular"):
        return httpx.Response(200, json={"results": [
            {"id": 42, "title": "Mock Movie", "release_date": "2020-05-01",
             "genre_ids": [878]},
            {"id": 66, "title": "Adult", "adult": True},
        ]})
    if path.endswith("/search/movie"):
        return httpx.Response(200, json={"results": [{"id": 42, "title": "Mock Movie",
                                                      "release_date": "2020-05-01"}]})
    return httpx.Response(404)


@pytest.fixture
def tmdb(monkeypatch):
    monkeypatch.setattr(get_settings(), "tmdb_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "tmdb_mode", "full")
    factory = ProviderFactory()
    factory.tmdb = TMDBProvider(client_for(tmdb_handler, "tmdb"))
    set_providers(factory)
    return factory


def test_tmdb_import_and_details(db, tmdb):
    service = MetadataService(db)
    assert service.import_list("movie", "popular") == 1
    title = db.scalar(select(Title))
    assert title.title == "Mock Movie" and title.detail_level == "summary"
    assert title.vote_average is None, "no rating is stored without votes"

    assert service.ensure_details(title) is None
    db.refresh(title)
    assert title.runtime_minutes == 121 and title.certification == "UA"
    assert [p.job for p in title.crew] == ["Director"]
    assert title.cast[0].person.name == "Actor"
    assert {e.provider: e.external_id for e in title.external_ids}["imdb"] == "tt0000042"
    assert title.videos[0].key == "abc"
    from app.models.metadata import TitleRelation, TitleStreaming
    from app.models.sentiment import ExternalReview

    assert db.scalar(select(ExternalReview)).source == "tmdb"
    assert db.scalar(select(TitleStreaming)).source == "JustWatch via TMDB"
    assert db.scalar(select(func.count(TitleRelation.title_id))) == 1
    assert db.scalar(select(ProviderSyncLog)).status == "success"


def test_providers_never_duplicate_a_title(db, tmdb):
    service = MetadataService(db)
    keyless = NormalizedTitle(
        media_type="movie", provider="wikidata", external_id="Q42", title="Mock Movie",
        overview="From Wikipedia.", release_date=__import__("datetime").date(2020, 5, 1),
        external_ids={"imdb": "tt0000042"}, genres=["drama"], detail_level="full",
    )
    service.upsert_many([keyless])
    service.upsert_many([run_async(tmdb.tmdb.details("movie", "42"))])
    rows = db.scalars(select(Title).where(Title.title == "Mock Movie")).all()
    assert len(rows) == 1
    merged = rows[0]
    assert merged.primary_provider == "tmdb" and merged.overview == "Overview."
    assert {e.provider for e in merged.external_ids} == {"wikidata", "imdb", "tmdb"}
    # A lower-priority refresh fills gaps but does not overwrite.
    service.upsert_many([keyless])
    db.refresh(merged)
    assert merged.overview == "Overview." and [g.slug for g in merged.genres] == ["science-fiction"]


def test_same_name_different_ids_stay_separate(db):
    from datetime import date

    service = MetadataService(db)
    for external in ("1", "2"):
        service.upsert_many([NormalizedTitle(
            media_type="movie", provider="tmdb", external_id=external, title="Twin",
            release_date=date(2000, 1, 1))])
    service.upsert_many([NormalizedTitle(
        media_type="tv", provider="tmdb", external_id="1", title="Twin",
        release_date=date(2000, 1, 1))])
    assert db.scalar(select(func.count(Title.id))) == 3


TVMAZE_SHOW = {
    "id": 5, "name": "Mock Show", "type": "Scripted", "language": "English",
    "genres": ["Drama", "Science-Fiction"], "status": "Ended", "premiered": "2018-01-01",
    "ended": "2019-01-01", "rating": {"average": 8.1}, "weight": 90, "runtime": 45,
    "network": {"name": "Net", "country": {"code": "US"}},
    "externals": {"imdb": "tt0000005"}, "summary": "<p>A <b>show</b> &amp; more.</p>",
    "image": {"original": "https://img.example/o.jpg"},
    "_embedded": {
        "cast": [{"person": {"id": 1, "name": "P"}, "character": {"name": "C"}}],
        "crew": [{"type": "Creator", "person": {"id": 2, "name": "Q"}}],
        "seasons": [{"number": 1, "premiereDate": "2018-01-01"}],
        "episodes": [{"season": 1, "number": 1, "name": "Pilot", "airdate": "2018-01-01"},
                     {"season": 1, "number": None, "name": "Special"}],
        "images": [],
    },
}


def test_tvmaze_normalisation(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "tvmaze_enabled", True)
    factory = ProviderFactory()
    factory.tvmaze = TVMazeProvider(client_for(
        lambda r: httpx.Response(200, json=TVMAZE_SHOW), "tvmaze"))
    set_providers(factory)
    item = run_async(factory.tvmaze.details("tv", "5"))
    assert item.overview == "A show & more."
    assert (item.number_of_seasons, item.number_of_episodes) == (1, 1)
    assert item.original_language == "en" and item.countries == ["US"]
    assert item.vote_average == 8.1 and item.vote_count is None
    title = MetadataService(db).upsert_many([item])[0]
    assert len(title.seasons[0].episodes) == 1
    assert factory.primary("tv").name == "tvmaze"
    assert factory.primary("movie") is None, "no movie provider without TMDB or Wikidata"


def wikidata_handler(request):
    if "sparql" in request.url.path:
        return httpx.Response(200, json={"results": {"bindings": [
            {"item": {"value": "http://www.wikidata.org/entity/Q10"},
             "itemLabel": {"value": "Some Director"}},
            {"item": {"value": "http://www.wikidata.org/entity/Q11"},
             "itemLabel": {"value": "psychological thriller film"}},
            {"item": {"value": "http://www.wikidata.org/entity/Q30"},
             "itemLabel": {"value": "United States"}, "country": {"value": "US"}},
        ]}})
    if request.url.host == "en.wikipedia.org":
        return httpx.Response(200, json={"query": {"pages": {"1": {
            "title": "Wiki Film", "extract": "Wiki Film is a thriller."}}}})

    def claim(value):
        return {"mainsnak": {"datavalue": {"value": value}}, "rank": "normal"}

    return httpx.Response(200, json={"entities": {"Q99": {
        "labels": {"en": {"value": "Wiki Film"}},
        "sitelinks": {"enwiki": {"title": "Wiki Film"}, "frwiki": {"title": "x"}},
        "claims": {
            "P57": [claim({"id": "Q10"})], "P136": [claim({"id": "Q11"})],
            "P495": [claim({"id": "Q30"})],
            "P577": [claim({"time": "+2011-00-00T00:00:00Z"})],
            "P2047": [claim({"amount": "+102", "unit": "http://x/entity/Q7727"})],
            "P345": [claim("tt0000099")],
        },
    }}})


def test_wikidata_normalisation_invents_nothing(monkeypatch):
    monkeypatch.setattr(get_settings(), "wikimedia_contact", "https://example.org/me")
    handler = client_for(wikidata_handler, "wd", hosts=("https://www.wikidata.org/w",))
    wiki = client_for(wikidata_handler, "wp", hosts=("https://en.wikipedia.org/w",))
    sparql = client_for(wikidata_handler, "wq", hosts=("https://query.wikidata.org",))
    provider = WikidataProvider(handler, sparql, wiki)
    film = run_async(provider.details("movie", "Q99"))
    assert film.title == "Wiki Film" and film.runtime == 102
    assert film.release_date.year == 2011 and film.countries == ["US"]
    assert film.genres == ["thriller"] and film.keywords == ["psychological thriller"]
    assert film.crew[0].name == "Some Director"
    assert film.vote_average is None and film.poster_url is None
    assert film.popularity_source == "wikidata_sitelinks"


def test_wikidata_requires_a_contact(monkeypatch):
    monkeypatch.setattr(get_settings(), "wikidata_enabled", True)
    monkeypatch.setattr(get_settings(), "wikimedia_contact", "")
    assert WikidataProvider().is_configured() is False
    monkeypatch.setattr(get_settings(), "wikimedia_contact", "https://example.org/me")
    provider = WikidataProvider()
    assert provider.is_configured()
    assert "https://example.org/me" in provider.client.headers["User-Agent"]


def test_app_works_without_any_provider(user_client, titles):
    status = ok_json(user_client.get("/api/system/status"))
    assert not any(p["configured"] for p in status["providers"])
    assert ok_json(user_client.get("/api/movies"))["total"] > 0
    refreshed = ok_json(user_client.post(
        f"/api/titles/{titles['Glass Hour']}/refresh"))
    assert refreshed["title"] == "Glass Hour"
    remote = ok_json(user_client.post("/api/search/remote", json={"query": "anything"}))
    assert remote["items"] == []
    attribution = ok_json(user_client.get("/api/system/attribution"))
    assert attribution["tmdb_notice"] == (
        "This product uses the TMDB API but is not endorsed or certified by TMDB.")


def test_provider_outage_keeps_cached_details(user_client, db, titles, monkeypatch):
    monkeypatch.setattr(get_settings(), "tmdb_api_key", "test-key")
    monkeypatch.setattr(get_settings(), "tmdb_mode", "full")
    factory = ProviderFactory()
    factory.tmdb = TMDBProvider(client_for(
        lambda r: httpx.Response(503), "tmdb", max_retries=0))
    set_providers(factory)
    detail = ok_json(user_client.post(f"/api/titles/{titles['Glass Hour']}/refresh"))
    assert detail["overview"] and "could not be reached" in detail["warning"]


def ok_json(response):
    assert response.status_code == 200, response.text
    return response.json()
