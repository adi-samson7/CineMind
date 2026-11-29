"""Provider data older than the retention limit is refreshed or removed."""

from datetime import timedelta

from sqlalchemy import func, select, update

from app.database.base import utcnow
from app.models.infra import ApiCacheEntry
from app.models.metadata import Title
from app.models.sentiment import ExternalReview
from app.providers.http_client import ResponseCache
from app.providers.metadata_normalizer import NormalizedReview
from app.services.retention import enforce_retention
from app.services.review_ingestion import ingest_reviews


def test_expired_provider_content_is_removed_but_history_survives(db, titles):
    old, fresh = titles["Paper Memory"], titles["Glass Hour"]
    cache = ResponseCache()
    cache.put("old-key", "tmdb", "https://example.test/a", {"a": 1}, timedelta(days=1))
    cache.put("new-key", "tmdb", "https://example.test/b", {"b": 1}, timedelta(days=1))
    ingest_reviews(db, old, [NormalizedReview("tmdb", "r1", "A", "A great film indeed.")])
    long_ago = utcnow() - timedelta(days=200)
    db.execute(update(ApiCacheEntry).where(ApiCacheEntry.cache_key == "old-key")
               .values(fetched_at=long_ago))
    db.execute(update(ExternalReview).values(fetched_at=long_ago))
    db.execute(update(Title).where(Title.id == old).values(updated_at=long_ago))
    db.commit()
    assert cache.get("old-key") is None, "expired data is not even an outage fallback"

    result = enforce_retention(db)
    assert result == {"cache_entries": 1, "reviews": 1, "refreshed": 0, "purged": 1}
    db.expire_all()
    removed = db.get(Title, old)
    assert removed.title == "Paper Memory" and removed.release_year == 2010
    assert removed.overview == "" and removed.vote_average is None
    assert removed.cast == [] and removed.keywords == []
    assert db.get(Title, fresh).overview
    assert db.scalar(select(func.count()).select_from(ExternalReview)) == 0
    assert cache.get("new-key") is not None
    assert enforce_retention(db)["purged"] == 0
