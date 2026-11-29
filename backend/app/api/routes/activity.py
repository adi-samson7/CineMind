"""Watchlist, status, ratings, feedback, history, episodes, lists, notes and reviews."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Query, Response
from pydantic import BaseModel, Field

from app.api.deps import DB, CurrentUser, rate_limit
from app.services.interaction_service import InteractionService
from app.services.library_service import LibraryService
from app.services.metadata_service import MetadataService
from app.services.recommendation_service import RecommendationService
from app.services.sentiment_service import SentimentService

router = APIRouter(tags=["activity"])


class RatingBody(BaseModel):
    rating: float = Field(ge=0.5, le=5)


class FeedbackBody(BaseModel):
    type: str = Field(max_length=20)
    explanation: str = Field("", max_length=1000)
    source: str = Field("", max_length=40)
    focus: list[str] = Field(default_factory=list, max_length=10)


class ToggleBody(BaseModel):
    value: bool = True


class WatchlistBody(BaseModel):
    priority: int = Field(0, ge=0, le=3)


class StatusBody(BaseModel):
    status: str | None = None
    watched_on: date | None = None


class ViewingBody(BaseModel):
    title_id: int
    watched_on: date = Field(default_factory=date.today)


class NoteBody(BaseModel):
    body: str = Field("", max_length=5000)


class ReviewBody(BaseModel):
    body: str = Field(min_length=3, max_length=8000)
    is_public: bool = False
    contains_spoilers: bool = False


class EpisodesBody(BaseModel):
    episode_ids: list[int] = Field(min_length=1, max_length=2000)
    watched: bool = True


class ListBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field("", max_length=500)


def service(db: DB, user: CurrentUser) -> InteractionService:
    return InteractionService(db, user.id)


# -- per title -------------------------------------------------------------------


@router.get("/titles/{title_id}/state")
def state(title_id: int, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.title(title_id)
    return interactions.state(title_id)


@router.put("/ratings/{title_id}")
def rate(title_id: int, body: RatingBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_rating(title_id, body.rating)
    return interactions.state(title_id)


@router.delete("/ratings/{title_id}")
def unrate(title_id: int, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_rating(title_id, None)
    return interactions.state(title_id)


@router.get("/ratings")
def ratings(user: CurrentUser, db: DB) -> dict:
    return {"items": LibraryService(db, user.id).rated()}


@router.put("/titles/{title_id}/feedback")
def feedback(title_id: int, body: FeedbackBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_feedback(title_id, body.type, body.explanation, body.source, body.focus)
    result = {"state": interactions.state(title_id), "characteristics": []}
    if body.type in ("more_like_this", "less_like_this"):
        # What most likely drives recommendations like this one.
        recs = RecommendationService(db, user.id)
        context = recs.context(require=title_id)
        position = context.catalog.index.get(title_id)
        if position is not None:
            result["characteristics"] = recs.characteristics(position)
    return result


@router.delete("/titles/{title_id}/feedback/{category}")
def clear_feedback(title_id: int, category: str, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.clear_feedback(title_id, category)
    return interactions.state(title_id)


@router.put("/titles/{title_id}/favorite")
def favorite(title_id: int, body: ToggleBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_favorite(title_id, body.value)
    return interactions.state(title_id)


@router.put("/watchlist/{title_id}")
def add_watchlist(
    title_id: int, user: CurrentUser, db: DB, body: WatchlistBody | None = None
) -> dict:
    interactions = service(db, user)
    interactions.set_watchlist(title_id, True, body.priority if body else 0)
    return interactions.state(title_id)


@router.delete("/watchlist/{title_id}")
def remove_watchlist(title_id: int, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_watchlist(title_id, False)
    return interactions.state(title_id)


@router.put("/titles/{title_id}/status")
def set_status(title_id: int, body: StatusBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_status(title_id, body.status, watched_on=body.watched_on)
    return interactions.state(title_id)


@router.put("/titles/{title_id}/note")
def set_note(title_id: int, body: NoteBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_note(title_id, body.body)
    return interactions.state(title_id)


# -- library views ------------------------------------------------------------------


@router.get("/watchlist")
def watchlist(
    user: CurrentUser, db: DB,
    tab: str = Query("want_to_watch"),
    media_type: str | None = Query(None, pattern="^(movie|tv)$"),
) -> dict:
    return LibraryService(db, user.id).watchlist(tab, media_type)


@router.get("/history")
def history(
    user: CurrentUser, db: DB,
    media_type: str | None = Query(None, pattern="^(movie|tv)$"),
    page: int = Query(1, ge=1), page_size: int = Query(40, ge=1, le=100),
) -> dict:
    return LibraryService(db, user.id).history(media_type, page, page_size)


@router.post("/history", status_code=201)
def log_viewing(body: ViewingBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.log_viewing(body.title_id, body.watched_on)
    return interactions.state(body.title_id)


@router.delete("/history/{event_id}", status_code=204)
def delete_viewing(event_id: int, user: CurrentUser, db: DB) -> Response:
    service(db, user).delete_viewing(event_id)
    return Response(status_code=204)


# -- episodes ------------------------------------------------------------------------


@router.put("/tv/{title_id}/episodes")
def set_episodes(title_id: int, body: EpisodesBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.set_episodes(title_id, body.episode_ids, body.watched)
    return {"progress": interactions.progress(title_id), "state": interactions.state(title_id)}


@router.put("/tv/{title_id}/seasons/{season_number}/watched")
def set_season(
    title_id: int, season_number: int, body: ToggleBody, user: CurrentUser, db: DB
) -> dict:
    interactions = service(db, user)
    title = interactions.title(title_id)
    season = MetadataService(db).ensure_season(title, season_number)
    today = date.today()
    ids = [
        e.id for e in (season.episodes if season else [])
        if not body.value or e.air_date is None or e.air_date <= today
    ]
    if ids:
        interactions.set_episodes(title_id, ids, body.value)
    return {"progress": interactions.progress(title_id), "state": interactions.state(title_id)}


@router.get("/tv/{title_id}/progress")
def progress(title_id: int, user: CurrentUser, db: DB) -> dict:
    return service(db, user).progress(title_id)


# -- custom lists ------------------------------------------------------------------------


def _list(db: DB, user: CurrentUser, list_id: int, with_items: bool = True) -> dict:
    row = service(db, user).get_list(list_id)
    return LibraryService(db, user.id).list_data(row, with_items=with_items)


@router.get("/lists")
def lists(user: CurrentUser, db: DB) -> dict:
    return {"lists": LibraryService(db, user.id).lists()}


@router.post("/lists", status_code=201)
def create_list(body: ListBody, user: CurrentUser, db: DB) -> dict:
    row = service(db, user).save_list(body.name, body.description)
    return LibraryService(db, user.id).list_data(row, with_items=True)


@router.get("/lists/{list_id}")
def get_list(list_id: int, user: CurrentUser, db: DB) -> dict:
    return _list(db, user, list_id)


@router.put("/lists/{list_id}")
def rename_list(list_id: int, body: ListBody, user: CurrentUser, db: DB) -> dict:
    service(db, user).save_list(body.name, body.description, list_id)
    return _list(db, user, list_id)


@router.delete("/lists/{list_id}", status_code=204)
def delete_list(list_id: int, user: CurrentUser, db: DB) -> Response:
    service(db, user).delete_list(list_id)
    return Response(status_code=204)


@router.put("/lists/{list_id}/items/{title_id}")
def list_item(
    list_id: int, title_id: int, body: ToggleBody, user: CurrentUser, db: DB
) -> dict:
    service(db, user).set_list_item(list_id, title_id, body.value)
    return _list(db, user, list_id, with_items=False)


# -- reviews & sentiment ----------------------------------------------------------------


@router.put("/reviews/{title_id}", dependencies=[rate_limit("review", 40, 300)])
def save_review(title_id: int, body: ReviewBody, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    # Anonymous guests cannot publish to other users.
    is_public = body.is_public and not user.is_guest
    interactions.set_review(title_id, body.body, is_public, body.contains_spoilers)
    SentimentService(db).analyze_title(title_id)
    own = next(
        (r for r in SentimentService(db).reviews(title_id, user.id, 200) if r["is_own"]), None
    )
    return {"state": interactions.state(title_id), "review": own}


@router.delete("/reviews/{title_id}")
def delete_review(title_id: int, user: CurrentUser, db: DB) -> dict:
    interactions = service(db, user)
    interactions.delete_review(title_id)
    SentimentService(db).analyze_title(title_id)
    return interactions.state(title_id)


@router.get("/titles/{title_id}/reviews")
def title_reviews(title_id: int, user: CurrentUser, db: DB) -> dict:
    service(db, user).title(title_id)
    return {"items": SentimentService(db).reviews(title_id, user.id)}


@router.get("/titles/{title_id}/sentiment", dependencies=[rate_limit("sentiment", 120, 60)])
def title_sentiment(title_id: int, user: CurrentUser, db: DB) -> dict:
    title = service(db, user).title(title_id)
    summary = SentimentService(db).analyze_title(title_id)
    if summary.get("total_reviews", 0) == 0:
        # Fetch provider reviews on first view (no-op without a review provider).
        if MetadataService(db).refresh_reviews(title):
            summary = SentimentService(db).analyze_title(title_id)
    return summary


@router.post("/titles/{title_id}/sentiment/refresh",
             dependencies=[rate_limit("sentiment-refresh", 10, 300)])
def refresh_sentiment(title_id: int, user: CurrentUser, db: DB) -> dict:
    title = service(db, user).title(title_id)
    added = MetadataService(db).refresh_reviews(title)
    return SentimentService(db).analyze_title(title_id) | {"new_reviews": added}
