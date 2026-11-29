"""Posters: TMDB first, with the metadata provider's artwork as the fallback.

Only image links are taken from TMDB. Films with no artwork at all can fall back
to a freely licensed poster recorded on Wikidata, which exists for few films.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.database.base import utcnow
from app.models.metadata import Title, TitleArtwork
from app.providers.errors import ProviderError, ProviderNotFound
from app.providers.provider_factory import get_providers
from app.providers.runner import run_async
from app.services.metadata_service import gather_limited

logger = logging.getLogger(__name__)
REFRESH_AFTER = timedelta(days=150)  # inside TMDB's six-month cache limit
RETRY_MISSING_AFTER = timedelta(days=30)
BATCH = 40


class ArtworkService:
    def __init__(self, db: Session):
        self.db = db
        self.providers = get_providers()

    def _due(self) -> list[tuple[int, str, str | None, str | None]]:
        now = utcnow()
        statement = (
            select(Title)
            .options(selectinload(Title.external_ids))
            .outerjoin(TitleArtwork, TitleArtwork.title_id == Title.id)
            .where(or_(
                TitleArtwork.title_id.is_(None),
                TitleArtwork.checked_at < now - REFRESH_AFTER,
                and_(TitleArtwork.poster_url.is_(None),
                     TitleArtwork.checked_at < now - RETRY_MISSING_AFTER),
            ))
            .order_by(Title.popularity.desc(), Title.id)
        )
        due = []
        for title in self.db.scalars(statement):
            ids = {e.provider: e.external_id for e in title.external_ids}
            if ids.get("tmdb") or ids.get("imdb"):
                due.append((title.id, title.media_type, ids.get("tmdb"), ids.get("imdb")))
        return due

    def sync_tmdb(
        self, limit: int | None = None, progress: Callable[[str], None] = logger.info
    ) -> dict:
        stats = {"checked": 0, "posters": 0, "failed": 0}
        if not get_settings().tmdb_configured:
            return stats
        due = self._due()[:limit]
        tmdb = self.providers.tmdb
        for start in range(0, len(due), BATCH):
            chunk = due[start : start + BATCH]
            self.db.commit()  # no write lock while waiting on the network
            results = run_async(gather_limited([
                lambda row=row: tmdb.artwork(row[1], row[2], row[3]) for row in chunk
            ]), 300)
            answered = 0
            for (title_id, *_), result in zip(chunk, results, strict=True):
                if isinstance(result, ProviderNotFound):
                    result = (None, None)
                if isinstance(result, BaseException):
                    stats["failed"] += 1
                    if isinstance(result, ProviderError):
                        stats["error"] = str(result)[:200]
                    else:
                        logger.warning("Artwork lookup failed: %s", type(result).__name__)
                    continue
                answered += 1
                row = self.db.get(TitleArtwork, title_id) or TitleArtwork(title_id=title_id)
                row.poster_url, row.backdrop_url = result
                row.checked_at = utcnow()
                self.db.add(row)
                stats["checked"] += 1
                stats["posters"] += bool(result[0])
            self.db.commit()
            progress(f"Posters: {start + len(chunk)}/{len(due)} titles looked up")
            if not answered:
                break  # TMDB is unreachable or rejecting the key; try again later
        return stats

    def fill_from_wikidata(self) -> int:
        wikidata = self.providers.wikidata
        if not wikidata.is_configured():
            return 0
        statement = (
            select(Title)
            .options(selectinload(Title.external_ids))
            .where(Title.media_type == "movie", Title.poster_url.is_(None))
        )
        wanted = {}
        for title in self.db.scalars(statement):
            if title.artwork and title.artwork.poster_url:
                continue
            qid = next((e.external_id for e in title.external_ids if e.provider == "wikidata"),
                       None)
            if qid:
                wanted[qid] = title.id
        if not wanted:
            return 0
        self.db.commit()
        try:
            posters = run_async(wikidata.posters(list(wanted)), 300)
        except ProviderError as exc:
            logger.warning("Wikidata posters unavailable: %s", exc)
            return 0
        for qid, url in posters.items():
            self.db.get(Title, wanted[qid]).poster_url = url
        self.db.commit()
        return len(posters)

    def sync(self, progress: Callable[[str], None] = logger.info) -> dict:
        stats = self.sync_tmdb(progress=progress)
        stats["wikidata_posters"] = self.fill_from_wikidata()
        return stats
