"""Runs only when ``TEST_DATABASE_URL`` points at PostgreSQL with pgvector."""

import os

import pytest
from alembic import command
from sqlalchemy import text

from app.database.base import Base
from app.database.session import get_engine, new_session
from app.database.vector_store import nearest_titles, pgvector_enabled
from app.ml.catalog import get_catalog
from app.providers.metadata_normalizer import NormalizedTitle
from app.services.metadata_service import MetadataService
from app.tests.test_system import alembic_config

pytestmark = pytest.mark.skipif(
    not os.environ.get("TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="needs TEST_DATABASE_URL pointing at PostgreSQL",
)


def test_pgvector_neighbours_match_the_in_memory_result(monkeypatch):
    from app.database import vector_store

    engine = get_engine()
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(alembic_config(), "head")
    vector_store._support.clear()
    db = new_session()
    try:
        words = ["space", "love", "murder", "magic", "war", "music"]
        MetadataService(db).upsert_many([
            NormalizedTitle(
                media_type="movie", provider="tmdb", external_id=str(i), title=f"Film {i}",
                overview=f"{words[i % 6]} {words[i % 3]} story number {i} about {words[i % 6]}",
            )
            for i in range(30)
        ])
        catalog = get_catalog(db, force=True)
        assert pgvector_enabled(db), "migration 0002 should add the vector column"
        stored = db.execute(text(
            "SELECT count(*) FROM title_embeddings WHERE embedding_vec IS NOT NULL")).scalar()
        assert stored == 30
        title_id = catalog.items[0].id
        from_database = nearest_titles(db, catalog, title_id, 5)
        monkeypatch.setattr(vector_store, "pgvector_enabled", lambda _db: False)
        in_memory = nearest_titles(db, catalog, title_id, 5)
        assert [round(s, 3) for _, s in from_database] == [round(s, 3) for _, s in in_memory]
        assert title_id not in [i for i, _ in from_database]
    finally:
        db.close()
        vector_store._support.clear()
