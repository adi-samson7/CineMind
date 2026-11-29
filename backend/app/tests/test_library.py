"""Related collections, content ratings, streaming filters and concurrent requests."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.models.activity import UserWatchlistItem
from app.models.metadata import Movie, Title, TitleStreaming
from app.models.ml import RecommendationResult
from app.tests.conftest import ok


def test_collection_siblings_are_shown(user_client, db, titles):
    names = ("Star Breaker", "Titan Strike", "Nova Assault")
    for name in names:
        movie = db.get(Movie, titles[name])
        movie.collection_id, movie.collection_name = "c1", "Breaker Saga"
    db.commit()
    related = ok(user_client.get(f"/api/titles/{titles['Star Breaker']}/similar"))
    assert related["collection"]["name"] == "Breaker Saga"
    # ordered by release date
    assert [i["title"] for i in related["collection"]["items"]] == ["Nova Assault", "Titan Strike"]
    other = ok(user_client.get(f"/api/titles/{titles['Glass Hour']}/similar"))
    assert other["collection"] is None


def test_content_certification_is_learned(user_client, db, titles):
    for name, rating in (("Paper Memory", "R"), ("Glass Hour", "R")):
        db.get(Title, titles[name]).certification = rating
    db.commit()
    for name in ("Paper Memory", "Glass Hour"):
        ok(user_client.put(f"/api/ratings/{titles[name]}", json={"rating": 5}))
    liked = ok(user_client.get("/api/analytics/taste"))["certifications"]["liked"]
    assert liked[0]["key"] == "R" and liked[0]["titles"] == 2


def test_streaming_filter_by_provider_and_country(user_client, db, titles):
    for name, country in (("Paper Memory", "IN"), ("Glass Hour", "US")):
        db.add(TitleStreaming(
            title_id=titles[name], country=country, provider_name="StreamCo",
            availability_type="subscription", source="test fixture"))
    db.commit()

    def search(**params):
        return [i["title"] for i in ok(user_client.get("/api/search", params=params))["items"]]

    assert search(streaming_provider="StreamCo", region="IN") == ["Paper Memory"]
    assert search(streaming_provider="StreamCo", region="us") == ["Glass Hour"]
    facets = ok(user_client.get("/api/search/facets"))
    assert [o["value"] for o in facets["streaming_regions"]] == ["IN", "US"]
    detail = ok(user_client.get(f"/api/titles/{titles['Paper Memory']}/streaming"))
    assert detail["status"] == "ok" and detail["items"][0]["source"] == "test fixture"
    assert detail["items"][0]["updated_at"]


def test_simultaneous_requests_do_not_fail_or_duplicate(user_client, db, titles):
    movie = titles["Night Ledger"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        pages = list(pool.map(
            lambda _: user_client.get("/api/recommendations/home").status_code, range(6)))
        saves = list(pool.map(
            lambda _: user_client.put(f"/api/watchlist/{movie}").status_code, range(6)))
    assert set(pages) == {200}, pages
    # A losing duplicate is reported as a retryable conflict, never a server error.
    assert set(saves) <= {200, 409} and 200 in saves, saves
    db.commit()
    assert db.scalar(select(func.count()).select_from(UserWatchlistItem)) == 1
    duplicated = db.execute(
        select(RecommendationResult.section, RecommendationResult.context_key,
               RecommendationResult.title_id, func.count())
        .group_by(RecommendationResult.section, RecommendationResult.context_key,
                  RecommendationResult.title_id)
        .having(func.count() > 1)
    ).all()
    assert duplicated == []
