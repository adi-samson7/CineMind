from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser, rate_limit
from app.services.metadata_service import MetadataService
from app.services.recommendation_service import RecommendationService
from app.services.search_service import DecisionRequest, SearchFilters, SearchService

router = APIRouter(tags=["search"])


class DiscoverRequest(BaseModel):
    query: str = Field(min_length=3, max_length=300)


class CompareRequest(BaseModel):
    title_ids: list[int] = Field(min_length=2, max_length=4)


class RemoteSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=120)
    media_type: str | None = Field(None, pattern="^(movie|tv)$")


@router.get("/search")
def search(filters: Annotated[SearchFilters, Query()], user: CurrentUser, db: DB) -> dict:
    return SearchService(db, user.id).search(filters)


@router.get("/search/facets")
def facets(user: CurrentUser, db: DB, media_type: str | None = None) -> dict:
    return SearchService(db, user.id).facets(media_type)


@router.get("/search/suggest")
def suggest(user: CurrentUser, db: DB, q: str = Query("", max_length=100)) -> dict:
    return SearchService(db, user.id).suggest(q)


@router.post("/search/remote", dependencies=[rate_limit("remote-search", 30, 300)])
def remote_search(body: RemoteSearchRequest, user: CurrentUser, db: DB) -> dict:
    """Ask the metadata providers for titles missing from the local catalogue."""
    titles, warnings = MetadataService(db).remote_search(body.query, body.media_type)
    return {
        "items": RecommendationService(db, user.id).annotate([t.id for t in titles]),
        "warnings": warnings,
    }


@router.post("/search/discover", dependencies=[rate_limit("discover", 60, 60)])
def discover(body: DiscoverRequest, user: CurrentUser, db: DB) -> dict:
    return SearchService(db, user.id).discover(body.query)


@router.get("/search/modes/{name}")
def mode(name: str, user: CurrentUser, db: DB,
         decade: int | None = Query(None, ge=1890, le=2090)) -> dict:
    return SearchService(db, user.id).mode(name, decade)


@router.post("/compare")
def compare(body: CompareRequest, user: CurrentUser, db: DB) -> dict:
    return SearchService(db, user.id).compare(body.title_ids)


@router.post("/decide")
def decide(body: DecisionRequest, user: CurrentUser, db: DB) -> dict:
    return SearchService(db, user.id).decide(body)
