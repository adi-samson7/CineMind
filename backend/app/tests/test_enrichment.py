from datetime import date

import httpx
from sqlalchemy import select

from app.core.config import get_settings
from app.models.metadata import Title
from app.providers.metadata_normalizer import NormalizedTitle
from app.providers.provider_factory import ProviderFactory, set_providers
from app.providers.wikidata_provider import WikidataProvider
from app.services.enrichment import enrich_credits
from app.services.metadata_service import MetadataService
from app.tests.test_providers import client_for


def binding(imdb, prop, ref, label):
    return {"imdb": {"value": imdb}, "film": {"value": "http://www.wikidata.org/entity/Q9"},
            "p": {"value": f"http://www.wikidata.org/prop/direct/{prop}"},
            "v": {"value": f"http://www.wikidata.org/entity/{ref}"},
            "vLabel": {"value": label}}


def sparql(request):
    query = request.url.params["query"]
    assert '"tt0000001"' in query and "bad" not in query, "ids are validated"
    return httpx.Response(200, json={"results": {"bindings": [
        binding("tt0000001", "P57", "Q1", "A Director"),
        binding("tt0000001", "P161", "Q2", "An Actor"),
        binding("tt0000001", "P161", "Q3", "Q3"),  # unlabelled: skipped
        binding("tt0000001", "P921", "Q4", "Time Travel"),
    ]}})


def test_credits_are_added_only_where_missing(db, monkeypatch):
    monkeypatch.setattr(get_settings(), "wikimedia_contact", "https://example.com")
    monkeypatch.setattr(get_settings(), "wikidata_enabled", True)
    factory = ProviderFactory()
    factory.wikidata = WikidataProvider(sparql=client_for(sparql, "wikidata-query"))
    set_providers(factory)
    MetadataService(db).upsert_many([NormalizedTitle(
        media_type="movie", provider="kaggle", external_id="1", title="Film",
        release_date=date(2000, 1, 1), external_ids={"imdb": "tt0000001"},
    ), NormalizedTitle(
        media_type="movie", provider="kaggle", external_id="2", title="Other",
        release_date=date(2001, 1, 1), external_ids={"imdb": "bad'}"},
    )])

    stats = enrich_credits(db)
    assert stats["credited"] == 1 and stats["with_subjects"] == 1
    film = db.scalar(select(Title).where(Title.title == "Film"))
    assert [c.person.name for c in film.cast] == ["An Actor"]
    assert [(c.person.name, c.job) for c in film.crew] == [("A Director", "Director")]
    assert [k.name for k in film.keywords] == ["time travel"]
    assert film.primary_provider == "kaggle", "the film's own data is kept"
    assert enrich_credits(db)["checked"] == 1, "credited films are not asked for again"
