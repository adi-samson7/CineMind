"""Background job queue stored in the database and the handlers it runs."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.database.session import session_scope
from app.models import activity as a
from app.models.infra import ApiCacheEntry, BackgroundJob
from app.models.metadata import Title
from app.models.sentiment import ExternalReview, SentimentResult

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 2


class PreloadPayload(BaseModel):
    movies: int = Field(300, ge=0, le=2000)
    shows: int = Field(200, ge=0, le=1000)


def _preload(db: Session, payload: dict) -> dict:
    from app.services.metadata_service import MetadataService

    options = PreloadPayload(**payload)
    stats = MetadataService(db).preload(options.movies, options.shows)
    _sync_artwork(db, {})
    _artifacts(db, {})
    return stats


def _sync_lists(db: Session, payload: dict) -> dict:
    from app.services.metadata_service import MetadataService

    service = MetadataService(db)
    names = {"movie": ("trending", "popular", "now_playing", "upcoming"),
             "tv": ("trending", "popular", "on_the_air", "upcoming")}
    return {f"{m}:{n}": service.import_list(m, n) for m, lists in names.items() for n in lists}


def _refresh_tracked(db: Session, payload: dict) -> dict:
    """Refresh stale metadata for titles people are following."""
    from app.services.metadata_service import MetadataService

    tracked = select(a.UserWatchlistItem.title_id).union(
        select(a.UserTitleStatus.title_id).where(a.UserTitleStatus.status == "watching")
    )
    service = MetadataService(db)
    refreshed = 0
    for title in db.scalars(select(Title).where(Title.id.in_(tracked))).all():
        if service.needs_details(title):
            service.ensure_details(title)
            service.refresh_reviews(title)
            refreshed += 1
        if refreshed >= 40:
            break
    return {"refreshed": refreshed}


def _sync_artwork(db: Session, payload: dict) -> dict:
    from app.services.artwork_service import ArtworkService

    return ArtworkService(db).sync()


def _artifacts(db: Session, payload: dict) -> dict:
    from app.ml.catalog import get_catalog

    catalog = get_catalog(db, force=True)
    return {"titles": len(catalog), "embedding_model": catalog.embedder.name}


def _sentiment(db: Session, payload: dict) -> dict:
    from app.services.sentiment_service import SentimentService

    analysed = select(SentimentResult.external_review_id).where(
        SentimentResult.external_review_id.is_not(None)
    )
    pending = db.scalars(
        select(ExternalReview.title_id).where(ExternalReview.id.not_in(analysed))
        .distinct().limit(50)
    ).all()
    service = SentimentService(db)
    done = 0
    for title_id in pending:
        if service.analyze_title(title_id)["status"] == "unavailable":
            break
        done += 1
    return {"titles": done}


def _evaluate(db: Session, payload: dict) -> dict:
    from app.services.analytics_service import AnalyticsService

    report = AnalyticsService.run_offline_evaluation(db)
    return {"status": report["status"],
            "calibration": AnalyticsService.refit_calibration(db)}


def _cleanup(db: Session, payload: dict) -> dict:
    from app.services.retention import enforce_retention
    from app.services.user_service import UserService

    retention = enforce_retention(db)
    guests = UserService(db).delete_inactive_guests()
    expired = db.execute(
        delete(ApiCacheEntry).where(ApiCacheEntry.expires_at < utcnow() - timedelta(days=30))
    ).rowcount
    old = db.execute(
        delete(BackgroundJob).where(BackgroundJob.created_at < utcnow() - timedelta(days=30))
    ).rowcount
    return {"cache_entries": expired, "jobs": old, "retention": retention,
            "guests": guests}


JOB_TYPES: dict[str, Callable[[Session, dict], dict]] = {
    "preload_catalog": _preload,
    "sync_artwork": _sync_artwork,
    "sync_lists": _sync_lists,
    "refresh_tracked": _refresh_tracked,
    "build_ml_artifacts": _artifacts,
    "analyze_sentiment": _sentiment,
    "evaluate_models": _evaluate,
    "cleanup": _cleanup,
}


def enqueue(
    db: Session, job_type: str, payload: dict | None = None, dedupe_key: str | None = None
) -> BackgroundJob:
    if dedupe_key:
        pending = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.dedupe_key == dedupe_key,
                BackgroundJob.status.in_(("queued", "running")),
            )
        )
        if pending:
            return pending
    job = BackgroundJob(job_type=job_type, payload=payload or {}, dedupe_key=dedupe_key,
                        status="queued", attempts=0)
    db.add(job)
    db.flush()
    return job


def run_next_job() -> bool:
    """Claim and execute one queued job. Returns ``False`` when the queue is empty."""
    with session_scope() as db:
        job = db.scalar(
            select(BackgroundJob).where(BackgroundJob.status == "queued")
            .order_by(BackgroundJob.id).limit(1)
        )
        if job is None:
            return False
        claimed = db.execute(
            update(BackgroundJob)
            .where(BackgroundJob.id == job.id, BackgroundJob.status == "queued")
            .values(status="running", started_at=utcnow(), attempts=job.attempts + 1)
        ).rowcount
        job_id, job_type, payload = job.id, job.job_type, dict(job.payload)
    if not claimed:
        return True
    error, result = None, None
    try:
        with session_scope() as db:
            result = JOB_TYPES[job_type](db, payload)
    except Exception as exc:  # a failing job must not stop the worker
        logger.exception("Job %s (%s) failed", job_id, job_type)
        error = f"{type(exc).__name__}: {exc}"[:2000]
    with session_scope() as db:
        job = db.get(BackgroundJob, job_id)
        if job:
            job.result, job.error, job.finished_at = result, error, utcnow()
            if error is None:
                job.status = "succeeded"
            else:
                job.status = "queued" if job.attempts < MAX_ATTEMPTS else "failed"
    return True


def recover_interrupted() -> None:
    with session_scope() as db:
        db.execute(
            update(BackgroundJob).where(BackgroundJob.status == "running")
            .values(status="queued")
        )
