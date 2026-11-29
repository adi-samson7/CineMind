"""Provider data-retention limits.

TMDB's API terms forbid keeping its data for more than six months. Records are
refreshed before that point; any that cannot be refreshed lose the provider's
content. The title itself stays so a user's history remains intelligible.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.models.infra import ApiCacheEntry
from app.models.metadata import Title, TitleArtwork, TitleStreaming
from app.models.sentiment import ExternalReview
from app.providers.provider_factory import get_providers
from app.services.metadata_service import MetadataService

logger = logging.getLogger(__name__)
MAX_AGE = timedelta(days=180)
REFRESH_AFTER = timedelta(days=150)
REFRESH_BATCH = 200


def _purge_content(db: Session, title: Title) -> None:
    title.overview, title.tagline = "", None
    title.poster_url = title.backdrop_url = title.homepage = None
    title.vote_average = title.vote_count = title.rating_source = None
    title.popularity = 0.0
    title.certification = None
    title.keywords, title.companies, title.networks = [], [], []
    title.cast.clear()
    title.crew.clear()
    title.videos.clear()
    for season in title.seasons:
        season.overview, season.poster_url = "", None
        for episode in season.episodes:
            episode.overview, episode.still_url = "", None
    db.execute(delete(TitleStreaming).where(TitleStreaming.title_id == title.id))
    title.detail_level, title.details_fetched_at = "summary", None


def enforce_retention(db: Session) -> dict[str, int]:
    now = utcnow()
    cache = db.execute(
        delete(ApiCacheEntry).where(ApiCacheEntry.fetched_at < now - MAX_AGE)
    ).rowcount
    reviews = db.execute(
        delete(ExternalReview).where(
            ExternalReview.source == "tmdb", ExternalReview.fetched_at < now - MAX_AGE
        )
    ).rowcount
    db.execute(delete(TitleArtwork).where(TitleArtwork.checked_at < now - MAX_AGE))
    db.commit()

    last_seen = func.coalesce(Title.updated_at, Title.created_at)
    old = list(
        db.scalars(
            select(Title)
            .where(Title.primary_provider == "tmdb", last_seen < now - REFRESH_AFTER,
                   Title.overview != "")
            .order_by(last_seen)
        )
    )
    service = MetadataService(db)
    refreshed = purged = 0
    configured = get_providers().tmdb.is_configured()
    for title in old:
        if configured and refreshed < REFRESH_BATCH:
            service.ensure_details(title, force=True)
            db.refresh(title)
        if title.updated_at >= now - REFRESH_AFTER:
            refreshed += 1
        elif title.updated_at < now - MAX_AGE:
            _purge_content(db, title)
            purged += 1
    db.commit()
    if purged:
        logger.info("Removed expired provider content from %d titles.", purged)
    return {"cache_entries": cache, "reviews": reviews, "refreshed": refreshed,
            "purged": purged}
