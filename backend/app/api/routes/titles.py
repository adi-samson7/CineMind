"""Title browsing and detail pages for movies, TV series and people."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DB, CurrentUser, rate_limit
from app.core.errors import NotFoundError
from app.services.interaction_service import InteractionService
from app.services.metadata_service import MetadataService
from app.services.recommendation_service import RecommendationService
from app.services.search_service import SearchFilters, SearchService
from app.services.title_service import TitleService

router = APIRouter(tags=["titles"])


def _browse(media_type: str, filters: SearchFilters, db: DB, user_id: int) -> dict:
    filters.media_type = media_type
    return SearchService(db, user_id).search(filters)


@router.get("/movies")
def movies(filters: Annotated[SearchFilters, Query()], user: CurrentUser, db: DB) -> dict:
    return _browse("movie", filters, db, user.id)


@router.get("/tv")
def tv_series(filters: Annotated[SearchFilters, Query()], user: CurrentUser, db: DB) -> dict:
    return _browse("tv", filters, db, user.id)


@router.get("/movies/lists/{name}")
def movie_list(name: str, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).provider_list("movie", name)


@router.get("/tv/lists/{name}")
def tv_list(name: str, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).provider_list("tv", name)


@router.get("/movies/{title_id}")
def movie_detail(title_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).detail(title_id, "movie")


@router.get("/tv/{title_id}")
def tv_detail(title_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).detail(title_id, "tv")


@router.get("/titles/{title_id}")
def title_detail(title_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).detail(title_id)


@router.post("/titles/{title_id}/refresh", dependencies=[rate_limit("refresh", 20, 300)])
def refresh_title(title_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).refresh(title_id)


@router.get("/titles/{title_id}/similar")
def similar(title_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).related(title_id)


@router.get("/titles/{title_id}/match")
def title_match(title_id: int, user: CurrentUser, db: DB) -> dict:
    TitleService(db, user).get(title_id)
    return RecommendationService(db, user.id).match_for(title_id)


@router.get("/titles/{title_id}/streaming")
def streaming(title_id: int, user: CurrentUser, db: DB, country: str | None = None) -> dict:
    return TitleService(db, user).streaming(title_id, country)


@router.get("/tv/{title_id}/seasons/{season_number}")
def season(title_id: int, season_number: int, user: CurrentUser, db: DB) -> dict:
    title = TitleService(db, user).get(title_id, "tv")
    found = MetadataService(db).ensure_season(title, season_number)
    if found is None:
        raise NotFoundError("Season not found.")
    watched = set(InteractionService(db, user.id).progress(title.id)["watched_episode_ids"])
    return {
        "season_number": found.season_number, "name": found.name, "overview": found.overview,
        "air_date": found.air_date, "poster_url": found.poster_url,
        "episodes": [
            {"id": e.id, "episode_number": e.episode_number, "name": e.name,
             "overview": e.overview, "air_date": e.air_date,
             "runtime_minutes": e.runtime_minutes, "still_url": e.still_url,
             "vote_average": e.vote_average, "watched": e.id in watched}
            for e in found.episodes
        ],
    }


@router.get("/people/{person_id}")
def person(person_id: int, user: CurrentUser, db: DB) -> dict:
    return TitleService(db, user).person(person_id)
