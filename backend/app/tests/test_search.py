from datetime import date

import pytest

from app.ml.query_parser import parse_query
from app.tests.conftest import ok


def names(data) -> list[str]:
    return [i["title"] for i in data["items"]]


def test_filters(user_client, titles):
    def search(**params):
        return ok(user_client.get("/api/search", params=params))

    assert names(search(q="paper mem"))[0] == "Paper Memory"
    korean = search(language="ko", genres="crime")
    assert korean["total"] == 4
    assert search(genres=["crime", "mystery"], language="ko")["total"] == 1
    assert all(i["media_type"] == "tv" for i in search(media_type="tv")["items"])
    assert all(2015 <= i["year"] <= 2018 for i in search(year_min=2015, year_max=2018)["items"])
    assert set(names(search(year=2013))) == {"Glass Hour", "Crown of Salt", "Saltmarsh Files"}
    assert all(i["vote_average"] >= 8 for i in search(rating_min=8)["items"])
    assert all(i["runtime_minutes"] <= 95
               for i in search(media_type="movie", runtime_max=95)["items"])
    assert names(search(seasons_min=5)) == ["Hearts on Floor Three"]
    assert set(names(search(series_kind="limited"))) == {"Saltmarsh Files", "Seoul Undertow"}
    assert search(episodes_min=12)["total"] == 2
    assert search(country="IN")["total"] == 2
    assert search(q="%_%")["total"] == 0
    first = search(sort="title", page_size=5)
    second = search(sort="title", page_size=5, page=2)
    assert first["pages"] > 1 and not set(names(first)) & set(names(second))
    ratings = [i["vote_average"] for i in search(sort="rating", page_size=10)["items"]]
    assert ratings == sorted(ratings, reverse=True)
    assert user_client.get("/api/search", params={"sort": "bogus"}).status_code == 422
    assert user_client.get("/api/search", params={"media_type": "book"}).status_code == 422


def test_facets_and_suggestions(user_client, titles):
    facets = ok(user_client.get("/api/search/facets"))
    assert {"ko", "en"} <= {o["value"] for o in facets["languages"]}
    assert facets["year_min"] == 2008
    suggestions = ok(user_client.get("/api/search/suggest", params={"q": "park"}))
    assert suggestions["people"][0]["name"] == "Park Do-yun"
    assert ok(user_client.get("/api/search/suggest", params={"q": "night"}))["titles"]


@pytest.mark.parametrize("text, expected", [
    ("Recommend underrated Korean crime thrillers",
     {"underrated": True, "languages": ["ko"], "genres": ["thriller", "crime"]}),
    ("Find intelligent science fiction movies released after 2015",
     {"media_type": "movie", "genres": ["science-fiction"], "year_min": 2016}),
    ("I want a short mystery series with a satisfying ending",
     {"media_type": "tv", "genres": ["mystery"], "max_seasons": 2,
      "avoid_traits": ["ambiguous_ending"]}),
    ("Recommend movies with unpredictable endings", {"traits": ["twist"]}),
    ("Find dark psychological dramas with excellent character development",
     {"genres": ["drama"], "traits": ["dark", "character_driven", "psychological"]}),
    ("Suggest something completely different from what I usually watch", {"different": True}),
    ("crime films from the 90s under 2 hours without romance",
     {"year_min": 1990, "year_max": 1999, "runtime_max": 120,
      "excluded_genres": ["romance"]}),
    ("a limited series", {"media_type": "tv", "series_kinds": ["limited"]}),
])
def test_query_parsing(text, expected):
    parsed = parse_query(text, today=date(2026, 11, 1)).to_dict()
    for key, value in expected.items():
        actual = parsed[key]
        if isinstance(value, list):
            assert set(value) <= set(actual), (key, actual)
        else:
            assert actual == value, (key, actual)


def test_query_parser_resolves_references(catalog, titles):
    parsed = parse_query(
        "Find movies similar to Letters Across Light but with more emotional storytelling",
        catalog)
    assert parsed.similar_to == [titles["Letters Across Light"]]
    assert parsed.traits == ["emotional"] and parsed.media_type == "movie"
    missing = parse_query("something like Zzyzx Qwerty", catalog)
    assert missing.unresolved_reference == "zzyzx qwerty" and not missing.similar_to


def discover(client, text):
    return ok(client.post("/api/search/discover", json={"query": text}))


def test_natural_language_discovery(user_client, titles):
    result = discover(user_client, "Find movies similar to Letters Across Light but with more "
                                   "emotional storytelling")
    assert names(result)[0] == "The Last Lullaby Station"
    assert "Letters Across Light" not in names(result)
    assert "Similar to Letters Across Light" in result["interpretation"]
    result = discover(user_client, "Korean crime thrillers")
    assert all(i["original_language"] == "ko" for i in result["items"]) and result["items"]
    assert "Korean language" in result["items"][0]["matched"]
    result = discover(user_client, "science fiction movies released after 2018")
    assert all(i["year"] > 2018 and "Science Fiction" in i["genres"] for i in result["items"])
    result = discover(user_client, "western musicals from the 1960s")
    assert result["relaxed"], "relaxed constraints are reported"


def test_discovery_modes(user_client, titles):
    ok(user_client.put(f"/api/ratings/{titles['Paper Memory']}", json={"rating": 5}))

    def mode(name, **params):
        return ok(user_client.get(f"/api/search/modes/{name}", params=params))

    for name in ("tonight", "hidden-gems", "similar-favorites", "outside-comfort-zone",
                 "acclaimed", "underrated", "international"):
        data = mode(name)
        assert data["items"], name
        assert "Paper Memory" not in names(data)
    assert all(i["year"] // 10 == 201 for i in mode("decade", decade=2010)["items"])
    assert all(i["runtime_minutes"] <= 100 for i in mode("short-movies")["items"])
    assert set(names(mode("limited-series"))) <= {"Saltmarsh Files", "Seoul Undertow"}
    assert all(i["status"] == "Ended" for i in mode("completed-series")["items"])
    assert all(i["original_language"] != "en" for i in mode("international")["items"])
    assert user_client.get("/api/search/modes/nope").status_code == 404


def test_decision_assistant(user_client, titles):
    result = ok(user_client.post("/api/decide", json={
        "minutes": 110, "media_type": "movie", "intensity": "light"}))
    assert 0 < len(result["picks"]) <= 5
    ids = [p["item"]["id"] for p in result["picks"]]
    assert len(ids) == len(set(ids))
    for pick in result["picks"]:
        assert pick["item"]["runtime_minutes"] <= 115
        assert "Horror" not in pick["item"]["genres"]
    none = ok(user_client.post("/api/decide", json={"minutes": 10}))
    assert none["picks"] == [] and none["note"]


def test_comparison(user_client, titles):
    ids = [titles["Mortal Archive"], titles["Titan Strike"]]
    blank = ok(user_client.post("/api/compare", json={"title_ids": ids}))
    assert "Rate a few titles" in blank["verdict"]
    for name in ("Signal of Thought", "The Quiet Equation", "Echoes of Being"):
        ok(user_client.put(f"/api/ratings/{titles[name]}", json={"rating": 5}))
    result = ok(user_client.post("/api/compare", json={"title_ids": ids}))
    assert result["verdict"].startswith("Mortal Archive is a better match")
    assert {"match", "cast", "directors", "popularity_percentile", "sentiment"} <= set(
        result["items"][0])
    mixed = user_client.post("/api/compare", json={
        "title_ids": [ids[0], titles["Mind Ward"]]})
    assert mixed.status_code == 422
    assert user_client.post("/api/compare", json={"title_ids": [ids[0]]}).status_code == 422
