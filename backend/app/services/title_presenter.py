"""Serialises titles for the API."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import metadata as m
from app.providers.metadata_normalizer import COUNTRY_NAMES, LANGUAGE_NAMES
from app.services.interaction_service import InteractionService


def load_titles(db: Session, ids: list[int]) -> dict[int, m.Title]:
    found: dict[int, m.Title] = {}
    unique = list(dict.fromkeys(ids))
    for start in range(0, len(unique), 500):
        statement = (
            select(m.Title)
            .options(selectinload(m.Title.tv_show), selectinload(m.Title.genres))
            .where(m.Title.id.in_(unique[start : start + 500]))
        )
        found.update({t.id: t for t in db.scalars(statement)})
    return found


def thumbnail(url: str | None) -> str | None:
    """Card-sized artwork: TVmaze originals are often twenty times larger than needed."""
    if url and "static.tvmaze.com" in url:
        return url.replace("/original_untouched/", "/medium_portrait/")
    return url


def card_data(title: m.Title) -> dict:
    show = title.tv_show if title.media_type == "tv" else None
    overview = title.overview or ""
    return {
        "id": title.id,
        "media_type": title.media_type,
        "title": title.title,
        "original_title": title.original_title,
        "year": title.release_year,
        "release_date": title.release_date,
        "poster_url": thumbnail(title.display_poster_url),
        "backdrop_url": title.display_backdrop_url,
        "vote_average": title.vote_average,
        "vote_count": title.vote_count,
        "rating_source": title.rating_source,
        "genres": [g.name for g in title.genres],
        "original_language": title.original_language,
        "language_name": LANGUAGE_NAMES.get(title.original_language or ""),
        "runtime_minutes": title.runtime_minutes,
        "number_of_seasons": show.number_of_seasons if show else None,
        "number_of_episodes": show.number_of_episodes if show else None,
        "status": title.status,
        "certification": title.certification,
        "overview": overview if len(overview) <= 320 else overview[:317].rsplit(" ", 1)[0] + "...",
    }


def cards(
    db: Session, user_id: int, ids: list[int], extras: dict[int, dict] | None = None
) -> list[dict]:
    """Cards in the order given, with the viewer's state and any recommendation data."""
    titles = load_titles(db, ids)
    states = InteractionService(db, user_id).states(list(titles))
    out = []
    for title_id in ids:
        title = titles.get(title_id)
        if title is None:
            continue
        extra = (extras or {}).get(title_id, {})
        out.append(
            card_data(title)
            | {"match": None, "explanations": [], "is_exploration": False}
            | extra
            | {"state": states[title_id]}
        )
    return out


def _people(rows) -> list[dict]:
    seen: dict[int, dict] = {}
    for row in rows:
        entry = seen.setdefault(
            row.person_id,
            {"id": row.person_id, "name": row.person.name,
             "profile_url": row.person.profile_url, "jobs": []},
        )
        job = getattr(row, "job", None)
        if job:
            entry["jobs"].append(job)
    return list(seen.values())


def detail_data(db: Session, title: m.Title) -> dict:
    crew = title.crew
    show = title.tv_show
    external = {e.provider: e.external_id for e in title.external_ids}
    videos = sorted(
        title.videos,
        key=lambda v: (v.video_type != "Trailer", not v.official, v.id),
    )
    data = card_data(title) | {
        "poster_url": title.display_poster_url,
        "overview": title.overview,
        "tagline": title.tagline,
        "countries": [
            {"code": c.country_code,
             "name": COUNTRY_NAMES.get(c.country_code, c.country_code)}
            for c in title.countries
        ],
        "imdb_rating": title.imdb_rating,
        "imdb_votes": title.imdb_votes,
        "homepage": title.homepage,
        "popularity": title.popularity,
        "directors": _people([c for c in crew if c.job == "Director"]),
        "writers": _people(
            [c for c in crew if c.job in ("Writer", "Screenplay", "Story", "Novel")]
        ),
        "creators": _people([c for c in crew if c.job == "Creator"]),
        "crew": _people(crew),
        "cast": [
            {"id": c.person_id, "name": c.person.name, "character": c.character,
             "profile_url": c.person.profile_url}
            for c in title.cast
        ],
        "companies": [
            {"name": c.name, "logo_url": c.logo_url, "country": c.origin_country}
            for c in title.companies
        ],
        "networks": [{"name": n.name, "logo_url": n.logo_url} for n in title.networks],
        "keywords": sorted(k.name for k in title.keywords),
        "videos": [
            {"site": v.site, "key": v.key, "name": v.name, "type": v.video_type,
             "official": v.official}
            for v in videos
        ],
        "external_ids": external,
        "primary_provider": title.primary_provider,
        "details_fetched_at": title.details_fetched_at,
        "movie": None,
        "tv": None,
        "seasons": [],
    }
    if title.movie:
        data["movie"] = {
            "budget": title.movie.budget, "revenue": title.movie.revenue,
            "collection_id": title.movie.collection_id,
            "collection_name": title.movie.collection_name,
        }
    if show:
        data["tv"] = {
            "first_air_date": title.release_date, "last_air_date": show.last_air_date,
            "next_episode_date": show.next_episode_date,
            "episode_runtime": show.episode_runtime, "in_production": show.in_production,
            "series_type": show.series_type,
        }
        data["seasons"] = [
            {"season_number": s.season_number, "name": s.name, "overview": s.overview,
             "air_date": s.air_date, "episode_count": s.episode_count,
             "poster_url": s.poster_url}
            for s in title.seasons
        ]
    return data
