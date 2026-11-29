from datetime import date, timedelta

from sqlalchemy import func, select

from app.models import activity as a
from app.tests.conftest import ok


def count(db, model) -> int:
    db.commit()
    return db.scalar(select(func.count()).select_from(model))


def revision(db) -> int:
    from app.models.ml import UserTasteProfile

    db.commit()
    db.expire_all()
    return db.scalar(select(UserTasteProfile.revision))


def test_rating_is_updated_not_duplicated(user_client, db, titles):
    movie = titles["Paper Memory"]
    ok(user_client.put(f"/api/ratings/{movie}", json={"rating": 4}))
    first = revision(db)
    ok(user_client.put(f"/api/ratings/{movie}", json={"rating": 4}))
    assert revision(db) == first, "repeating a rating is not a new signal"
    assert ok(user_client.put(f"/api/ratings/{movie}", json={"rating": 2.5}))["rating"] == 2.5
    assert count(db, a.UserRating) == 1 and revision(db) == first + 1
    for bad in (0, 6, 3.3):
        assert user_client.put(f"/api/ratings/{movie}", json={"rating": bad}).status_code == 422
    assert ok(user_client.delete(f"/api/ratings/{movie}"))["rating"] is None
    assert user_client.put("/api/ratings/999999", json={"rating": 3}).status_code == 404


def test_feedback_is_exclusive_per_category(user_client, db, titles):
    movie = titles["Glass Hour"]
    url = f"/api/titles/{movie}/feedback"
    ok(user_client.put(f"/api/watchlist/{movie}"))
    ok(user_client.put(url, json={"type": "liked"}))
    ok(user_client.put(url, json={"type": "liked"}))
    state = ok(user_client.put(url, json={"type": "disliked"}))["state"]
    assert state["reaction"] == "disliked" and state["watchlist"] is False
    assert count(db, a.RecommendationFeedback) == 1
    state = ok(user_client.put(url, json={"type": "not_interested"}))["state"]
    assert state["interest"] == "not_interested"
    state = ok(user_client.put(url, json={"type": "loved"}))["state"]
    assert state["reaction"] == "loved" and state["interest"] is None
    result = ok(user_client.put(url, json={"type": "more_like_this"}))
    assert result["characteristics"], "likely drivers are offered for steering"
    assert ok(user_client.delete(f"{url}/reaction"))["reaction"] is None
    assert user_client.put(url, json={"type": "nonsense"}).status_code == 422


def test_already_watched_does_not_invent_a_date(user_client, db, titles):
    movie = titles["Paper Memory"]
    state = ok(user_client.put(f"/api/titles/{movie}/feedback",
                               json={"type": "already_watched"}))["state"]
    assert state["status"] == "watched" and state["viewings"] == []


def test_watchlist_status_and_rewatch(user_client, db, titles):
    movie = titles["Night Ledger"]
    assert ok(user_client.put(f"/api/watchlist/{movie}"))["watchlist"]
    ok(user_client.put(f"/api/watchlist/{movie}"))
    assert count(db, a.UserWatchlistItem) == 1
    assert ok(user_client.get("/api/watchlist"))["counts"]["want_to_watch"] == 1

    state = ok(user_client.put(f"/api/titles/{movie}/status", json={"status": "watched"}))
    assert state["watchlist"] is False and state["watch_count"] == 1
    ok(user_client.put(f"/api/titles/{movie}/status", json={"status": "watched"}))
    assert count(db, a.UserWatchEvent) == 1

    earlier = (date.today() - timedelta(days=40)).isoformat()
    state = ok(user_client.post(
        "/api/history", json={"title_id": movie, "watched_on": earlier}), 201)
    ok(user_client.post("/api/history", json={"title_id": movie, "watched_on": earlier}), 201)
    assert state["watch_count"] == 2
    tabs = ok(user_client.get("/api/watchlist", params={"tab": "rewatch"}))
    assert [i["id"] for i in tabs["items"]] == [movie]
    future = (date.today() + timedelta(days=2)).isoformat()
    assert user_client.post(
        "/api/history", json={"title_id": movie, "watched_on": future}).status_code == 422
    event = ok(user_client.get(f"/api/titles/{movie}/state"))["viewings"][0]["id"]
    assert user_client.delete(f"/api/history/{event}").status_code == 204
    assert count(db, a.UserWatchEvent) == 1
    assert ok(user_client.put(
        f"/api/titles/{movie}/status", json={"status": None}))["status"] is None


def test_episode_progress(user_client, db, titles):
    show = titles["Nine Lanterns"]  # ended, two seasons of four episodes
    season = ok(user_client.get(f"/api/tv/{show}/seasons/1"))
    ids = [e["id"] for e in season["episodes"]]
    result = ok(user_client.put(f"/api/tv/{show}/episodes", json={"episode_ids": ids[:2]}))
    progress = result["progress"]
    assert result["state"]["status"] == "watching"
    assert progress["watched_episodes"] == 2 and progress["total_episodes"] == 8
    assert progress["next_episode"]["episode_number"] == 3
    assert progress["last_watched"] == {
        "id": ids[1], "season_number": 1, "episode_number": 2, "name": "Episode 2"}
    ok(user_client.put(f"/api/tv/{show}/episodes", json={"episode_ids": ids[:2]}))
    assert count(db, a.UserEpisodeProgress) == 2
    ok(user_client.put(f"/api/tv/{show}/seasons/1/watched", json={"value": True}))
    result = ok(user_client.put(f"/api/tv/{show}/seasons/2/watched", json={"value": True}))
    assert result["state"]["status"] == "completed"
    assert result["progress"]["percent"] == 100
    history = ok(user_client.get("/api/history"))["items"][0]
    assert history["progress"]["seasons_watched"] == {"1": 4, "2": 4}
    result = ok(user_client.put(
        f"/api/tv/{show}/seasons/1/watched", json={"value": False}))
    assert result["progress"]["watched_episodes"] == 4
    movie = titles["Paper Memory"]
    assert user_client.put(
        f"/api/tv/{movie}/episodes", json={"episode_ids": ids[:1]}).status_code == 422
    other = titles["Mind Ward"]
    assert user_client.put(
        f"/api/tv/{other}/episodes", json={"episode_ids": ids[:1]}).status_code == 404


def test_custom_lists_and_notes(user_client, titles):
    created = ok(user_client.post(
        "/api/lists", json={"name": "Korean picks", "description": "d"}), 201)
    assert user_client.post("/api/lists", json={"name": "korean PICKS"}).status_code == 409
    for name in ("Night Ledger", "Cold Harbor Debt", "Night Ledger"):
        ok(user_client.put(
            f"/api/lists/{created['id']}/items/{titles[name]}", json={"value": True}))
    detail = ok(user_client.get(f"/api/lists/{created['id']}"))
    assert [i["title"] for i in detail["items"]] == ["Night Ledger", "Cold Harbor Debt"]
    renamed = ok(user_client.put(f"/api/lists/{created['id']}", json={"name": "K-crime"}))
    assert renamed["name"] == "K-crime"
    ok(user_client.put(
        f"/api/lists/{created['id']}/items/{titles['Night Ledger']}", json={"value": False}))
    assert ok(user_client.get("/api/lists"))["lists"][0]["count"] == 1
    assert user_client.delete(f"/api/lists/{created['id']}").status_code == 204

    movie = titles["Paper Memory"]
    assert ok(user_client.put(
        f"/api/titles/{movie}/note", json={"body": " Rewatch "}))["note"] == "Rewatch"
    assert ok(user_client.put(f"/api/titles/{movie}/note", json={"body": ""}))["note"] == ""


def test_detail_pages(user_client, titles):
    movie = ok(user_client.get(f"/api/movies/{titles['Paper Memory']}"))
    assert movie["directors"][0]["name"] == "Kai Aster" and movie["cast"]
    assert movie["state"]["rating"] is None and movie["warning"] is None
    show = ok(user_client.get(f"/api/tv/{titles['Nine Lanterns']}"))
    assert show["number_of_seasons"] == 2 and len(show["seasons"]) == 2
    assert show["creators"] and show["progress"]["total_episodes"] == 8
    assert user_client.get(f"/api/movies/{titles['Nine Lanterns']}").status_code == 404
    similar = ok(user_client.get(f"/api/titles/{titles['Paper Memory']}/similar"))
    assert similar["items"] and all(i["media_type"] == "movie" for i in similar["items"])
    match = ok(user_client.get(f"/api/titles/{titles['Paper Memory']}/match"))
    assert match["match"] is None, "no match score without any evidence"
    streaming = ok(user_client.get(f"/api/titles/{titles['Paper Memory']}/streaming"))
    assert streaming == {"country": "IN", "available_countries": [], "items": [],
                         "status": "not_configured"}
    person = ok(user_client.get(f"/api/people/{movie['directors'][0]['id']}"))
    assert {i["title"] for i in person["titles"]} == {"Paper Memory", "Fourth Recursion"}


def test_preferences(user_client, titles):
    options = ok(user_client.get("/api/preferences/options"))
    assert len(options["genres"]) >= 18 and options["style_questions"]
    saved = ok(user_client.put("/api/preferences", json={
        "genres": {"horror": -1, "drama": 1}, "languages": ["HI"], "eras": ["1990s"],
        "style": {"slow_burn": 1}, "content_type": "tv"}))
    assert saved["genres"] == {"horror": -1, "drama": 1} and saved["languages"] == ["hi"]
    partial = ok(user_client.put("/api/preferences", json={"countries": ["in"]}))
    assert partial["countries"] == ["IN"] and partial["languages"] == ["hi"]
    for bad in ({"genres": {"nope": 1}}, {"content_type": "radio"}, {"eras": ["1840s"]},
                {"style": {"dark": 5}}):
        assert user_client.put("/api/preferences", json=bad).status_code == 422
    clash = user_client.post("/api/preferences/onboarding", json={
        "loved_title_ids": [titles["Glass Hour"]],
        "disliked_title_ids": [titles["Glass Hour"]]})
    assert clash.status_code == 422
    override = ok(user_client.put(
        "/api/preferences/traits/dark", json={"verdict": "rejected"}))
    assert override["trait_overrides"] == {"dark": "rejected"}
    assert user_client.put(
        "/api/preferences/traits/unknown", json={"verdict": "rejected"}).status_code == 422
