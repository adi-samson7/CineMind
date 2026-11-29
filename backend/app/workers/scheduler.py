"""A single daemon thread that schedules periodic work and drains the job queue."""

from __future__ import annotations

import logging
import threading
from datetime import timedelta

from sqlalchemy import func, select

from app.core.config import get_settings
from app.database.base import utcnow
from app.database.session import session_scope
from app.models.infra import BackgroundJob
from app.models.metadata import Title
from app.workers.jobs import enqueue, recover_interrupted, run_next_job

logger = logging.getLogger(__name__)


class Scheduler:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def schedule_due(self) -> None:
        refresh = timedelta(hours=get_settings().catalog_refresh_hours)
        periods = {
            "sync_artwork": timedelta(hours=6),
            "sync_lists": refresh,
            "refresh_tracked": refresh,
            "analyze_sentiment": timedelta(hours=6),
            "evaluate_models": timedelta(days=1),
            "cleanup": timedelta(days=7),
        }
        with session_scope() as db:
            if not db.scalar(select(func.count(Title.id))):
                return  # nothing to maintain until the catalogue is loaded
            for job_type, period in periods.items():
                last = db.scalar(
                    select(func.max(BackgroundJob.created_at))
                    .where(BackgroundJob.job_type == job_type)
                )
                if last is None or utcnow() - last >= period:
                    enqueue(db, job_type, dedupe_key=job_type)

    def warm_up(self) -> None:
        """Load models in the background so the first request does not wait for them."""
        from app.ml.catalog import get_catalog
        from app.ml.collections import THEMES, members
        from app.ml.sentiment.classifier import get_classifier

        try:
            with session_scope() as db:
                if not db.scalar(select(func.count(Title.id))):
                    return
                catalog = get_catalog(db)
                for theme in THEMES:  # the first home page would otherwise pay for this
                    members(catalog, theme, [])
                catalog.embedder.encode(["warm up"])  # loads the text model
            get_classifier()
            logger.info("Recommendation and sentiment models are ready.")
        except Exception:
            logger.warning("Model warm-up failed; models will load on demand.", exc_info=True)

    def _run(self) -> None:
        interval = max(get_settings().job_poll_seconds, 1.0)
        ticks = 0
        recover_interrupted()
        self.warm_up()
        # Let the server finish starting before doing heavy work.
        self._stop.wait(interval)
        while not self._stop.is_set():
            try:
                if ticks % 60 == 0:
                    self.schedule_due()
                ticks += 1
                if run_next_job():
                    continue
            except Exception:
                logger.exception("Background scheduler error")
            self._stop.wait(interval)

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="jobs", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
            self._thread = None
        self._stop.clear()
