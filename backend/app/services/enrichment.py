"""Fills catalogue gaps from Wikidata (CC0): credits for existing films, newer films.

Credits are matched by IMDb id and only added where a film has none. Wikidata
does not reliably record billing order, so cast order is approximate.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date

from sqlalchemy import exists, select, text
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.models.metadata import Keyword, Title, TitleCast, TitleCrew, TitleExternalId
from app.providers.errors import ProviderError
from app.providers.metadata_normalizer import NormalizedCredit, NormalizedTitle
from app.providers.provider_factory import get_providers
from app.providers.runner import run_async
from app.services.metadata_service import MetadataService

logger = logging.getLogger(__name__)
CREDIT_BATCH = 250
FILM_BATCH = 100
FIRST_NEW_YEAR = 2018
MIN_SITELINKS = 8


def _without_credits(db: Session) -> list[tuple[int, str]]:
    return list(
        db.execute(
            select(Title.id, TitleExternalId.external_id)
            .join(TitleExternalId, TitleExternalId.title_id == Title.id)
            .where(
                Title.media_type == "movie",
                TitleExternalId.provider == "imdb",
                ~exists().where(TitleCast.title_id == Title.id),
                ~exists().where(TitleCrew.title_id == Title.id),
            )
            .order_by(Title.popularity.desc(), Title.id)
        ).all()
    )


def enrich_credits(
    db: Session, limit: int | None = None, progress: Callable[[str], None] = logger.info
) -> dict[str, int]:
    wikidata = get_providers().wikidata
    stats = {"checked": 0, "credited": 0, "with_subjects": 0, "failed_batches": 0}
    if not wikidata.is_configured():
        progress("Wikidata is off: set WIKIMEDIA_CONTACT in .env.")
        return stats
    todo = _without_credits(db)[:limit]
    service = MetadataService(db)
    for start in range(0, len(todo), CREDIT_BATCH):
        chunk = todo[start : start + CREDIT_BATCH]
        db.commit()  # no write lock while waiting on the network
        try:
            found = run_async(wikidata.credits_by_imdb([imdb for _, imdb in chunk]), 240)
        except (ProviderError, TimeoutError) as exc:
            stats["failed_batches"] += 1
            logger.warning("Wikidata credits batch failed: %s", exc)
            continue
        for title_id, imdb in chunk:
            stats["checked"] += 1
            entry = found.get(imdb)
            if not entry:
                continue
            title = db.get(Title, title_id)
            item = NormalizedTitle(
                media_type="movie", provider="wikidata", external_id=entry["film"],
                title=title.title,
                cast=[NormalizedCredit(qid, name, known_for="Acting", order=order)
                      for order, (qid, name) in enumerate(entry["cast"])],
                crew=[NormalizedCredit(qid, name, job=job, department=department)
                      for qid, name, job, department in entry["crew"]],
            )
            if item.cast:
                service._replace_cast(title, item)
            if item.crew:
                service._replace_crew(title, item)
            subjects = dict.fromkeys(s.lower()[:150] for s in entry["subjects"])
            if subjects and not title.keywords:
                title.keywords = [service._get_or_create(Keyword, {"name": s}) for s in subjects]
                stats["with_subjects"] += 1
            if item.cast or item.crew:
                stats["credited"] += 1
                if title.primary_provider != "tmdb":  # keeps TMDB's retention clock honest
                    title.updated_at = utcnow()  # tells the running app to re-index
        db.commit()
        db.expunge_all()
        service = MetadataService(db)
        progress(f"Credits: {start + len(chunk)}/{len(todo)} films checked, "
                 f"{stats['credited']} credited")
    return stats


def import_recent_films(
    db: Session, first_year: int = FIRST_NEW_YEAR, min_sitelinks: int = MIN_SITELINKS,
    progress: Callable[[str], None] = logger.info,
) -> dict[str, int]:
    """Films released from ``first_year`` to today, by Wikipedia coverage."""
    wikidata = get_providers().wikidata
    stats = {"found": 0, "stored": 0, "failed_batches": 0}
    if not wikidata.is_configured():
        progress("Wikidata is off: set WIKIMEDIA_CONTACT in .env.")
        return stats
    service = MetadataService(db)
    db.execute(text("ANALYZE"))
    db.commit()
    for year in range(first_year, date.today().year + 1):
        try:
            ids = run_async(wikidata.ids_released_in(year, min_sitelinks), 240)
        except (ProviderError, TimeoutError) as exc:
            stats["failed_batches"] += 1
            progress(f"{year}: Wikidata query failed ({exc}); skipped.")
            continue
        stats["found"] += len(ids)
        for start in range(0, len(ids), FILM_BATCH):
            db.commit()
            try:
                films = run_async(wikidata.films(ids[start : start + FILM_BATCH]), 600)
            except (ProviderError, TimeoutError) as exc:
                stats["failed_batches"] += 1
                logger.warning("Wikidata film batch failed: %s", exc)
                continue
            stats["stored"] += len(service.upsert_many(films))
            db.expunge_all()
            service = MetadataService(db)
        progress(f"{year}: {len(ids)} films found; {stats['stored']} stored so far")
    return stats
