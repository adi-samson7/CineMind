"""Keyless movie metadata from Wikidata (CC0) and Wikipedia intros (CC BY-SA).

Used unless TMDB is the metadata provider. Wikidata supplies no audience ratings
or reviews, and posters for only the few films with a freely licensed one. Popularity is the number of Wikipedia
language editions that cover the film, and is labelled as such.
"""

from __future__ import annotations

import asyncio
import re
from datetime import date, timedelta
from urllib.parse import quote

from app.core.config import get_settings
from app.providers.base import MetadataProvider
from app.providers.errors import ProviderNotFound
from app.providers.http_client import ProviderHttpClient
from app.providers.metadata_normalizer import (
    NormalizedCompany,
    NormalizedCredit,
    NormalizedTitle,
    canonical_genres,
    parse_date,
    positive_int,
)

FILM = "Q11424"
# language QID -> (ISO code, share of a preload, minimum sitelinks)
LANGUAGE_SEEDS: dict[str, tuple[str, float, int]] = {
    "Q1860": ("en", 0.46, 55),
    "Q1568": ("hi", 0.12, 14),
    "Q9176": ("ko", 0.09, 18),
    "Q5287": ("ja", 0.09, 22),
    "Q5885": ("ta", 0.05, 8),
    "Q8097": ("te", 0.04, 7),
    "Q36236": ("ml", 0.03, 6),
    "Q150": ("fr", 0.05, 30),
    "Q1321": ("es", 0.04, 30),
    "Q188": ("de", 0.03, 30),
}
CREW_PROPERTIES = {
    "P57": ("Director", "Directing"),
    "P58": ("Writer", "Writing"),
    "P162": ("Producer", "Production"),
    "P86": ("Original Music Composer", "Sound"),
    "P344": ("Director of Photography", "Camera"),
}
IMDB_ID = re.compile(r"tt\d{7,10}")
CAST_LIMIT = 15
_SUBGENRE_NOISE = re.compile(r"\b(film|films|movie|cinema)\b")


def genre_terms(label: str) -> tuple[list[str], str | None]:
    """Split a Wikidata genre label into canonical genres and a specific keyword."""
    text = label.lower().replace("science fiction", "science-fiction")
    text = " ".join(_SUBGENRE_NOISE.sub(" ", text).split())
    canonical: list[str] = []
    for word, slug in (
        ("science-fiction", "science-fiction"), ("action", "action"), ("adventure", "adventure"),
        ("animated", "animation"), ("anime", "animation"), ("animation", "animation"),
        ("comedy", "comedy"), ("crime", "crime"), ("gangster", "crime"), ("heist", "crime"),
        ("noir", "crime"), ("documentary", "documentary"), ("drama", "drama"),
        ("family", "family"), ("children", "family"), ("fantasy", "fantasy"),
        ("historical", "history"), ("biographical", "history"), ("horror", "horror"),
        ("musical", "music"), ("mystery", "mystery"), ("detective", "mystery"),
        ("romance", "romance"), ("romantic", "romance"), ("thriller", "thriller"),
        ("spy", "thriller"), ("war", "war"), ("western", "western"),
    ):
        if re.search(rf"\b{word}\b", text) and slug not in canonical:
            canonical.append(slug)
    keyword = None
    if text and not canonical_genres(text) and text != "science-fiction":
        keyword = text.replace("science-fiction", "science fiction")
    return canonical, keyword


class WikidataProvider(MetadataProvider):
    name = "wikidata"
    label = "Wikidata & Wikipedia"
    homepage = "https://www.wikidata.org"
    media_types = ("movie",)
    attribution = (
        "Movie facts from Wikidata (CC0). Descriptions from Wikipedia contributors, "
        "licensed under CC BY-SA 4.0."
    )

    def __init__(
        self,
        client: ProviderHttpClient | None = None,
        sparql: ProviderHttpClient | None = None,
        wiki: ProviderHttpClient | None = None,
    ):
        contact = get_settings().wikimedia_contact.strip()
        agent = {"User-Agent": f"CineMindBot/1.0 ({contact}) python-httpx"} if contact else {}
        self.client = client or ProviderHttpClient(
            "wikidata", ["https://www.wikidata.org/w"], headers=agent, rate_limit=(4, 1.0),
            timeout=40,
        )
        self.sparql = sparql or ProviderHttpClient(
            "wikidata-query", ["https://query.wikidata.org"], headers=agent,
            rate_limit=(1, 1.5), timeout=65, max_retries=2,
        )
        self.wiki = wiki or ProviderHttpClient(
            "wikipedia", ["https://en.wikipedia.org/w"], headers=agent, rate_limit=(4, 1.0),
            timeout=30,
        )

    def is_configured(self) -> bool:
        settings = get_settings()
        return settings.wikidata_enabled and bool(settings.wikimedia_contact.strip())

    async def _query(self, sparql: str) -> list[dict]:
        data = await self.sparql.get_json(
            "/sparql", {"query": sparql, "format": "json"}, ttl=timedelta(days=7)
        )
        return data.get("results", {}).get("bindings", [])

    async def popular_ids(self, language_qid: str, min_links: int, limit: int) -> list[str]:
        rows = await self._query(
            "SELECT ?item ?links WHERE { "
            f"?item wdt:P364 wd:{language_qid}; wdt:P31 wd:{FILM}; wikibase:sitelinks ?links. "
            f"FILTER(?links >= {int(min_links)}) }} ORDER BY DESC(?links) LIMIT {int(limit)}"
        )
        return [r["item"]["value"].rsplit("/", 1)[-1] for r in rows]

    async def recent_ids(self, limit: int = 60) -> list[str]:
        today = date.today()
        since = today - timedelta(days=270)
        rows = await self._query(
            "SELECT ?item (MAX(?l) AS ?links) WHERE { "
            f"?item wdt:P31 wd:{FILM}; wdt:P577 ?d; wikibase:sitelinks ?l. "
            f'FILTER(?d >= "{since}T00:00:00Z"^^xsd:dateTime && '
            f'?d <= "{today}T23:59:59Z"^^xsd:dateTime && ?l >= 12) }} '
            f"GROUP BY ?item ORDER BY DESC(?links) LIMIT {int(limit)}"
        )
        return [r["item"]["value"].rsplit("/", 1)[-1] for r in rows]

    async def ids_released_in(self, year: int, min_links: int) -> list[str]:
        """Films first released in ``year`` (up to today), most widely covered first."""
        end = min(date(year + 1, 1, 1), date.today() + timedelta(days=1))
        rows = await self._query(
            "SELECT ?item (MAX(?l) AS ?links) WHERE { "
            f"?item wdt:P31 wd:{FILM}; wdt:P577 ?d; wikibase:sitelinks ?l. "
            f'FILTER(?d >= "{int(year)}-01-01T00:00:00Z"^^xsd:dateTime && '
            f'?d < "{end}T00:00:00Z"^^xsd:dateTime && ?l >= {int(min_links)}) }} '
            "GROUP BY ?item ORDER BY DESC(?links) LIMIT 3000"
        )
        return [r["item"]["value"].rsplit("/", 1)[-1] for r in rows]

    async def credits_by_imdb(self, imdb_ids: list[str]) -> dict[str, dict]:
        """Cast, crew and main subjects for films with these IMDb ids."""
        wanted = [i for i in dict.fromkeys(imdb_ids) if IMDB_ID.fullmatch(i)]
        if not wanted:
            return {}
        values = " ".join(f'"{i}"' for i in wanted)
        props = " ".join(f"wdt:{p}" for p in (*CREW_PROPERTIES, "P161", "P921"))
        rows = await self._query(
            f"SELECT ?imdb ?film ?p ?v ?vLabel WHERE {{ VALUES ?imdb {{ {values} }} "
            f"?film wdt:P345 ?imdb; wdt:P31 wd:{FILM}. VALUES ?p {{ {props} }} ?film ?p ?v. "
            'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". } }'
        )
        out: dict[str, dict] = {}
        for row in rows:
            ref = row["v"]["value"].rsplit("/", 1)[-1]
            label = row.get("vLabel", {}).get("value", "")
            if not label or label == ref or not ref.startswith("Q"):
                continue  # unlabelled entity or a literal value
            entry = out.setdefault(
                row["imdb"]["value"],
                {"film": row["film"]["value"].rsplit("/", 1)[-1],
                 "cast": [], "crew": [], "subjects": []},
            )
            prop = row["p"]["value"].rsplit("/", 1)[-1]
            if prop == "P161":
                if len(entry["cast"]) < CAST_LIMIT and (ref, label) not in entry["cast"]:
                    entry["cast"].append((ref, label))
            elif prop == "P921":
                entry["subjects"].append(label)
            else:
                job, department = CREW_PROPERTIES[prop]
                entry["crew"].append((ref, label, job, department))
        return out

    async def popular_catalog(self, limit: int) -> list[NormalizedTitle]:
        ids: list[str] = []
        for qid, (_code, share, min_links) in LANGUAGE_SEEDS.items():
            try:
                ids += await self.popular_ids(qid, min_links, max(5, round(limit * share)))
            except Exception:  # one slow language query must not abort the preload
                if not ids:
                    raise
        return await self.films(list(dict.fromkeys(ids))[:limit])

    async def list_titles(self, media_type, list_name, page=1):
        if media_type != "movie":
            return []
        if list_name in ("now_playing", "new"):
            return await self.films(await self.recent_ids())
        if list_name != "popular":
            return []  # no trending, upcoming or rating signals exist here
        ids = await self.popular_ids("Q1860", 80, 200)
        start = (page - 1) * 20
        return await self.films(ids[start : start + 20])

    async def search(self, query, media_type):
        if media_type != "movie":
            return []
        data = await self.client.get_json(
            "/api.php",
            {"action": "query", "list": "search", "format": "json", "srlimit": 12,
             "srsearch": f"{query} haswbstatement:P31={FILM}"},
            ttl=timedelta(days=1),
        )
        ids = [r["title"] for r in data.get("query", {}).get("search", [])]
        return await self.films(ids)

    async def details(self, media_type, external_id, *, force_refresh=False):
        films = await self.films([external_id])
        if not films:
            raise ProviderNotFound(f"Wikidata has no film {external_id}.")
        return films[0]

    # -- entity loading --------------------------------------------------------

    async def _entities(self, ids: list[str]) -> dict[str, dict]:
        chunks = [ids[i : i + 50] for i in range(0, len(ids), 50)]
        responses = await asyncio.gather(
            *(
                self.client.get_json(
                    "/api.php",
                    {"action": "wbgetentities", "format": "json", "ids": "|".join(chunk),
                     "props": "labels|descriptions|claims|sitelinks", "languages": "en|mul"},
                    ttl=timedelta(hours=get_settings().cache_ttl_detail_hours),
                )
                for chunk in chunks
            )
        )
        merged: dict[str, dict] = {}
        for response in responses:
            merged.update(response.get("entities", {}))
        return merged

    async def posters(self, ids: list[str]) -> dict[str, str]:
        """Film posters hosted on Wikimedia Commons, for the few films that have one."""
        entities = await self._entities(ids)
        found = {qid: _poster_url(entity) for qid, entity in entities.items()}
        return {qid: url for qid, url in found.items() if url and qid in ids}

    async def _labels(self, ids: list[str]) -> dict[str, dict]:
        """English labels plus ISO country/language codes for referenced entities."""
        out: dict[str, dict] = {}
        for start in range(0, len(ids), 150):
            values = " ".join(f"wd:{i}" for i in ids[start : start + 150])
            rows = await self._query(
                "SELECT ?item ?itemLabel ?country ?lang WHERE { "
                f"VALUES ?item {{ {values} }} "
                "OPTIONAL { ?item wdt:P297 ?country } OPTIONAL { ?item wdt:P218 ?lang } "
                'SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". } }'
            )
            for row in rows:
                qid = row["item"]["value"].rsplit("/", 1)[-1]
                entry = out.setdefault(qid, {})
                label = row.get("itemLabel", {}).get("value", "")
                if label and label != qid:
                    entry["label"] = label
                for key in ("country", "lang"):
                    if key in row:
                        entry.setdefault(key, row[key]["value"])
        return out

    async def _extracts(self, titles: list[str]) -> dict[str, str]:
        out: dict[str, str] = {}

        async def fetch(chunk: list[str]) -> None:
            data = await self.wiki.get_json(
                "/api.php",
                {"action": "query", "format": "json", "prop": "extracts", "exintro": 1,
                 "explaintext": 1, "redirects": 1, "exlimit": 20, "titles": "|".join(chunk)},
                ttl=timedelta(hours=get_settings().cache_ttl_detail_hours),
            )
            query = data.get("query", {})
            alias = {}
            for key in ("normalized", "redirects"):
                for item in query.get(key, []):
                    alias[item["to"]] = alias.get(item["from"], item["from"])
            for page in query.get("pages", {}).values():
                if page.get("extract"):
                    out[page["title"]] = page["extract"]
                    out[alias.get(page["title"], page["title"])] = page["extract"]

        await asyncio.gather(*(fetch(titles[i : i + 20]) for i in range(0, len(titles), 20)))
        return out

    async def films(self, ids: list[str]) -> list[NormalizedTitle]:
        if not ids:
            return []
        entities = await self._entities(ids)
        references: list[str] = []
        for entity in entities.values():
            for prop, limit in (("P136", 8), ("P364", 3), ("P495", 4), ("P161", 12),
                                ("P57", 4), ("P58", 5), ("P162", 3), ("P86", 2), ("P344", 2),
                                ("P272", 4), ("P921", 8)):
                references += _item_ids(entity, prop)[:limit]
        labels = await self._labels(list(dict.fromkeys(references)))
        article_titles = [
            e["sitelinks"]["enwiki"]["title"]
            for e in entities.values()
            if "enwiki" in e.get("sitelinks", {})
        ]
        extracts = await self._extracts(article_titles)
        results = []
        for qid in ids:
            entity = entities.get(qid)
            if entity:
                film = self._film(qid, entity, labels, extracts)
                if film:
                    results.append(film)
        return results

    def _film(self, qid, entity, labels, extracts) -> NormalizedTitle | None:
        def label_of(ref: str) -> str | None:
            return labels.get(ref, {}).get("label")

        name = _text(entity.get("labels", {}))
        if not name:
            return None
        article = entity.get("sitelinks", {}).get("enwiki", {}).get("title")
        overview = extracts.get(article or "", "").strip()
        if not overview:
            overview = _text(entity.get("descriptions", {}))
        dates = [
            parse_date(v["time"].lstrip("+").replace("-00", "-01"))
            for v in _values(entity, "P577")
            if isinstance(v, dict) and "time" in v
        ]
        durations = [
            positive_int(float(v["amount"]))
            for v in _values(entity, "P2047")
            if isinstance(v, dict) and v.get("unit", "").endswith("Q7727")
        ]
        languages = [labels.get(i, {}).get("lang") for i in _item_ids(entity, "P364")[:3]]
        title = NormalizedTitle(
            media_type="movie",
            provider="wikidata",
            external_id=qid,
            title=name,
            overview=overview[:2500],
            original_language=next((c for c in languages if c), None),
            release_date=min((d for d in dates if d), default=None),
            runtime=next((d for d in durations if d), None),
            popularity=float(len(entity.get("sitelinks", {}))),
            popularity_source="wikidata_sitelinks",
            poster_url=_poster_url(entity),
            countries=[
                c for c in (labels.get(i, {}).get("country")
                            for i in _item_ids(entity, "P495")[:4]) if c
            ],
            external_ids={"wikidata": qid},
            detail_level="full",
        )
        for ref in _item_ids(entity, "P136")[:8]:
            label = label_of(ref)
            if label:
                genres, keyword = genre_terms(label)
                title.genres += [g for g in genres if g not in title.genres]
                if keyword:
                    title.keywords.append(keyword)
        title.keywords += [
            lbl.lower() for lbl in (label_of(i) for i in _item_ids(entity, "P921")[:8]) if lbl
        ]
        for order, ref in enumerate(_item_ids(entity, "P161")[:12]):
            if label_of(ref):
                title.cast.append(
                    NormalizedCredit(ref, label_of(ref), known_for="Acting", order=order)
                )
        for prop, (job, department) in CREW_PROPERTIES.items():
            for ref in _item_ids(entity, prop)[:4]:
                if label_of(ref):
                    title.crew.append(
                        NormalizedCredit(ref, label_of(ref), job=job, department=department)
                    )
        title.companies = [
            NormalizedCompany(ref, label_of(ref))
            for ref in _item_ids(entity, "P272")[:4] if label_of(ref)
        ]
        for prop, provider in (("P345", "imdb"), ("P4947", "tmdb")):
            value = next((v for v in _values(entity, prop) if isinstance(v, str)), None)
            if value:
                title.external_ids[provider] = value
        return title


def _poster_url(entity: dict) -> str | None:
    """P3383 is "film poster"; the general image property is often not a poster."""
    name = next((v for v in _values(entity, "P3383") if isinstance(v, str)), None)
    if not name:
        return None
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(name)}?width=500"


def _text(values: dict) -> str:
    entry = values.get("en") or values.get("mul") or {}
    return entry.get("value", "")


def _values(entity: dict, prop: str) -> list:
    claims = entity.get("claims", {}).get(prop, [])
    claims = [c for c in claims if c.get("rank") != "deprecated"]
    claims.sort(key=lambda c: c.get("rank") != "preferred")
    return [
        c["mainsnak"]["datavalue"]["value"]
        for c in claims
        if c.get("mainsnak", {}).get("datavalue")
    ]


def _item_ids(entity: dict, prop: str) -> list[str]:
    return [v["id"] for v in _values(entity, prop) if isinstance(v, dict) and "id" in v]
