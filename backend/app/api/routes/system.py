"""Analytics, integration status, attribution and administration."""

from __future__ import annotations

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text

from app.api.deps import DB, AdminUser, CurrentUser, rate_limit
from app.core.config import get_settings
from app.core.errors import ValidationFailed
from app.ml.embeddings import embedding_status
from app.ml.sentiment.classifier import sentiment_status
from app.models.infra import BackgroundJob, ProviderSyncLog
from app.models.metadata import Title
from app.models.sentiment import ExternalReview, SentimentModelVersion
from app.providers.provider_factory import get_providers
from app.services.analytics_service import AnalyticsService
from app.workers.jobs import JOB_TYPES, enqueue

router = APIRouter()


@router.get("/analytics/taste", tags=["analytics"])
def taste(user: CurrentUser, db: DB) -> dict:
    return AnalyticsService(db, user.id).taste()


@router.get("/analytics/evolution", tags=["analytics"])
def evolution(user: CurrentUser, db: DB) -> dict:
    return AnalyticsService(db, user.id).evolution()


@router.get("/analytics/stats", tags=["analytics"])
def stats(user: CurrentUser, db: DB) -> dict:
    return AnalyticsService(db, user.id).stats()


@router.get("/analytics/performance", tags=["analytics"])
def performance(user: CurrentUser, db: DB) -> dict:
    return AnalyticsService(db, user.id).performance()


@router.post("/analytics/evaluate", tags=["analytics"],
             dependencies=[rate_limit("evaluate", 6, 300)])
def run_evaluation(admin: AdminUser, db: DB, k: int = Query(10, ge=1, le=50)) -> dict:
    report = AnalyticsService.run_offline_evaluation(db, k)
    return {"report": report, "calibration": AnalyticsService.refit_calibration(db)}


@router.get("/system/health", tags=["system"])
def health(db: DB) -> dict:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/system/attribution", tags=["system"])
def attribution() -> dict:
    return {
        "tmdb_notice": get_providers().tmdb.attribution,
        "providers": [
            {"name": p["name"], "label": p["label"], "attribution": p["attribution"],
             "homepage": p["homepage"], "configured": p["configured"]}
            for p in get_providers().status()
        ],
        "streaming": "Streaming availability, when shown, is supplied by JustWatch via TMDB.",
    }


@router.get("/system/status", tags=["system"])
def status(user: CurrentUser, db: DB) -> dict:
    settings = get_settings()
    counts = dict(
        db.execute(select(Title.media_type, func.count()).group_by(Title.media_type)).all()
    )
    latest_sentiment = db.scalar(
        select(SentimentModelVersion).order_by(SentimentModelVersion.id.desc()).limit(1)
    )
    result = {
        "catalog": {"movies": counts.get("movie", 0), "tv": counts.get("tv", 0),
                    "provider_reviews": db.scalar(select(func.count(ExternalReview.id)))},
        "providers": get_providers().status(),
        "ml": {"embeddings": embedding_status(), "sentiment": sentiment_status() | {
            "last_used": latest_sentiment.name if latest_sentiment else None}},
        "database": db.get_bind().dialect.name,
        "background_jobs": settings.background_jobs_enabled,
        "is_admin": user.is_admin,
        "jobs": [],
        "sync_logs": [],
    }
    if user.is_admin:
        result["jobs"] = [
            {"id": j.id, "type": j.job_type, "status": j.status, "created_at": j.created_at,
             "finished_at": j.finished_at, "error": j.error, "result": j.result}
            for j in db.scalars(
                select(BackgroundJob).order_by(BackgroundJob.id.desc()).limit(15)
            )
        ]
        result["sync_logs"] = [
            {"provider": log.provider, "operation": log.operation, "status": log.status,
             "items": log.items, "message": log.message, "at": log.created_at}
            for log in db.scalars(
                select(ProviderSyncLog).order_by(ProviderSyncLog.id.desc()).limit(15)
            )
        ]
    return result


class JobRequest(BaseModel):
    job_type: str = Field(max_length=40)
    payload: dict = Field(default_factory=dict)


@router.post("/system/jobs", status_code=202, tags=["system"],
             dependencies=[rate_limit("jobs", 20, 300)])
def create_job(body: JobRequest, admin: AdminUser, db: DB) -> dict:
    if body.job_type not in JOB_TYPES:
        raise ValidationFailed("Unknown job type.")
    job = enqueue(db, body.job_type, body.payload, dedupe_key=body.job_type)
    return {"id": job.id, "status": job.status}
