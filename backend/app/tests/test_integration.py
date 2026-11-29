"""The end-to-end learning workflow from the specification, through the HTTP API."""

from app.tests.conftest import ok, register


def ranking(client) -> dict[str, tuple[int, int]]:
    """title -> (rank, match) for unseen movies, without exploration noise."""
    data = ok(client.get("/api/recommendations",
                         params={"media_type": "movie", "limit": 60, "exploration": False}))
    return {item["title"]: (rank, item["match"]) for rank, item in enumerate(data["items"])}


def scores(client, titles, names) -> dict[str, int]:
    return {n: ok(client.get(f"/api/titles/{titles[n]}/match"))["match"] for n in names}


def test_learning_workflow(client, titles):
    # 1. register
    user = register(client)
    assert user["onboarding_completed"] is False

    # 2. onboarding
    ok(client.post("/api/preferences/onboarding", json={
        "genres": {"science-fiction": 1, "thriller": 1},
        "languages": ["en"], "content_type": "both",
        "loved_title_ids": [titles["Fourth Recursion"]],
        "disliked_title_ids": [],
    }))
    assert ok(client.get("/api/auth/me"))["onboarding_completed"] is True

    # 3. initial recommendations reflect onboarding
    initial = ranking(client)
    assert "Fourth Recursion" not in initial, "titles named during onboarding are not re-offered"
    assert all(match is not None for _, match in initial.values())
    top_ten = [name for name, (rank, _) in initial.items() if rank < 10]
    assert any(n in top_ten for n in ("Paper Memory", "Signal of Thought", "The Quiet Equation"))

    probes = ["The Quiet Equation", "Mortal Archive", "Echoes of Being",
              "Titan Strike", "Nova Assault", "Orbital Fury"]
    before = scores(client, titles, probes)

    # 4. the user loves a philosophical film
    ok(client.put(f"/api/ratings/{titles['Signal of Thought']}", json={"rating": 5}))

    # 5. the profile updates
    taste = ok(client.get("/api/analytics/taste"))
    assert taste["signals"] == 2
    assert any(g["key"] == "science-fiction" for g in taste["genres"]["liked"])
    assert any(d["key"] == "Ada Verne" for d in taste["directors"]["liked"])

    # 6. recommendations reflect the new preference
    after_like = scores(client, titles, probes)
    for name in ("The Quiet Equation", "Mortal Archive"):
        assert after_like[name] > before[name], f"{name} should rise after a related 5-star rating"
    liked_ranking = ranking(client)
    assert liked_ranking["The Quiet Equation"][0] < initial["The Quiet Equation"][0] + 1
    assert "Signal of Thought" not in liked_ranking

    # 7. the user dislikes an action film
    ok(client.put(f"/api/titles/{titles['Star Breaker']}/feedback",
                  json={"type": "disliked", "explanation": "Too much noise"}))

    # 8. similar content ranks lower
    after_dislike = scores(client, titles, probes)
    for name in ("Titan Strike", "Nova Assault", "Orbital Fury"):
        assert after_dislike[name] < after_like[name], f"{name} should fall after a dislike"
    # one dislike must not condemn the whole genre
    assert after_dislike["The Quiet Equation"] >= before["The Quiet Equation"]
    final = ranking(client)
    assert "Star Breaker" not in final
    assert final["The Quiet Equation"][0] < final["Titan Strike"][0]

    # 9. analytics reflect the change
    taste = ok(client.get("/api/analytics/taste"))
    assert taste["signals"] == 3
    disliked_people = {d["key"] for d in taste["directors"]["disliked"]}
    assert "Rex Dalton" in disliked_people
    assert "science-fiction" in {g["key"] for g in taste["genres"]["liked"]}
    assert taste["summary"]
    evolution = ok(client.get("/api/analytics/evolution"))
    assert evolution["periods"] and evolution["snapshots"]
    stats = taste["stats"]
    assert stats["ratings_count"] == 1 and stats["average_rating"] == 5


def test_recommendations_are_explained_from_real_signals(client, titles):
    register(client)
    ok(client.put(f"/api/ratings/{titles['Paper Memory']}", json={"rating": 5}))
    ok(client.put(f"/api/ratings/{titles['Fourth Recursion']}", json={"rating": 4.5}))
    items = ok(client.get("/api/recommendations", params={"limit": 12}))["items"]
    rated = {titles["Paper Memory"], titles["Fourth Recursion"]}
    personal = 0
    for item in items:
        assert item["explanations"], item["title"]
        for reason in item["explanations"]:
            evidence = reason["evidence"]
            if reason["kind"] == "similar_title":
                assert evidence["title_id"] in rated
                personal += 1
            if "title_ids" in evidence:
                assert set(evidence["title_ids"]) <= rated
            # nothing may claim an onboarding choice that was never made
            assert "You chose" not in reason["text"]
    assert personal > 0


def test_home_and_daily_are_stable_and_exclude_rejected(client, titles):
    register(client)
    ok(client.post("/api/preferences/onboarding",
                   json={"genres": {"crime": 1}, "loved_title_ids": [titles["Night Ledger"]]}))
    home = ok(client.get("/api/recommendations/home"))
    sections = {s["id"]: s for s in home["sections"]}
    assert {"continue", "daily", "recommended-movie", "recommended-tv", "hidden-gems"} <= set(sections)
    assert all(i["media_type"] == "tv" for i in sections["recommended-tv"]["items"])
    first = ok(client.get("/api/recommendations/daily"))
    assert 0 < len(first["items"]) <= 5
    assert ok(client.get("/api/recommendations/daily"))["items"][0]["id"] == first["items"][0]["id"]
    rejected = first["items"][0]["id"]
    ok(client.put(f"/api/titles/{rejected}/feedback", json={"type": "not_interested"}))
    again = ok(client.get("/api/recommendations/daily"))
    assert rejected not in [i["id"] for i in again["items"]]
    for section in ok(client.get("/api/recommendations/home"))["sections"]:
        assert rejected not in [i["id"] for i in section["items"]], section["id"]


def test_two_users_get_different_recommendations(app, titles):
    from app.tests.conftest import make_client

    with make_client(app) as thinker, make_client(app) as action_fan:
        register(thinker, "thinker@example.com")
        register(action_fan, "action@example.com")
        for client_, liked in ((thinker, ("Signal of Thought", "The Quiet Equation")),
                               (action_fan, ("Star Breaker", "Titan Strike"))):
            ok(client_.post("/api/preferences/onboarding",
                            json={"genres": {"science-fiction": 1}}))
            for name in liked:
                ok(client_.put(f"/api/ratings/{titles[name]}", json={"rating": 5}))
        a, b = ranking(thinker), ranking(action_fan)
        assert a["Mortal Archive"][0] < a["Nova Assault"][0]
        assert b["Nova Assault"][0] < b["Mortal Archive"][0]
        assert a["Echoes of Being"][1] > b["Echoes of Being"][1]
