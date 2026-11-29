from __future__ import annotations

from fastapi import APIRouter, Query

from app.api.deps import DB, CurrentUser, rate_limit
from app.services import profile_state
from app.services.recommendation_service import RecommendationService, clear_caches

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


@router.get("")
def recommendations(
    user: CurrentUser, db: DB,
    media_type: str | None = Query(None, pattern="^(movie|tv)$"),
    limit: int = Query(30, ge=1, le=60),
    exploration: bool = True,
) -> dict:
    service = RecommendationService(db, user.id)
    items = service.recommend(media_type, limit, exploration=None if exploration else 0.0)
    context = service.context()
    return {
        "items": items,
        "model": {
            "weights": context.scored.weights,
            "maturity": round(context.profile.maturity, 3),
            "signals": context.profile.signal_count,
            "collaborative_available": context.scored.collaborative.available,
            "collaborative_reason": context.scored.collaborative.reason,
        },
    }


@router.get("/home")
def home(user: CurrentUser, db: DB) -> dict:
    return RecommendationService(db, user.id).home()


@router.get("/daily")
def daily(user: CurrentUser, db: DB) -> dict:
    return RecommendationService(db, user.id).daily()


@router.get("/hidden-gems")
def hidden_gems(
    user: CurrentUser, db: DB, media_type: str | None = Query(None, pattern="^(movie|tv)$")
) -> dict:
    return {"items": RecommendationService(db, user.id).hidden_gems(24, media_type)}


@router.get("/because")
def because(user: CurrentUser, db: DB) -> dict:
    return {"sections": RecommendationService(db, user.id).because_you_liked(8, 12)}


@router.get("/collections")
def collections(user: CurrentUser, db: DB) -> dict:
    return {"collections": RecommendationService(db, user.id).collections(10)}


@router.post("/refresh", dependencies=[rate_limit("rec-refresh", 12, 60)])
def refresh(user: CurrentUser, db: DB) -> dict:
    """Force the profile and scores to be recomputed."""
    revision = profile_state.touch(db, user.id)
    db.commit()
    clear_caches()
    return {"revision": revision}
