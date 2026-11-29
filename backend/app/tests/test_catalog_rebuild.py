import time

from sqlalchemy import select

from app.database.base import utcnow
from app.ml import catalog as module
from app.models.metadata import Title


def test_large_catalogue_rebuilds_behind_the_previous_index(db, titles, monkeypatch):
    monkeypatch.setattr(module, "BACKGROUND_REBUILD_SIZE", 1)
    monkeypatch.setattr(module, "MIN_REBUILD_SECONDS", 0)
    first = module.get_catalog(db, force=True)
    title = db.scalar(select(Title))
    title.overview = "A completely new description."
    title.updated_at = utcnow()
    db.commit()

    assert module.get_catalog(db) is first, "the caller is not made to wait"
    for _ in range(200):
        if not module._rebuilding:
            break
        time.sleep(0.05)
    second = module.get_catalog(db)
    assert second is not first
    assert second.get(title.id).overview == "A completely new description."
