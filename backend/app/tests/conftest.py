"""Every test runs against its own database with network providers disabled.

Set ``TEST_DATABASE_URL`` to run the suite against PostgreSQL instead.
"""

from __future__ import annotations

import atexit
import os
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np
import pytest

_HOME = Path(tempfile.mkdtemp(prefix="cinemind-tests-"))
atexit.register(shutil.rmtree, _HOME, ignore_errors=True)
os.environ.update(
    CINEMIND_IGNORE_ENV_FILE="1",
    APP_ENV="test",
    CINEMIND_HOME=str(_HOME),
    DATABASE_URL=f"sqlite:///{(_HOME / 'bootstrap.db').as_posix()}",
    SECRET_KEY="test-secret-key-that-is-long-enough-for-hmac",
    EMBEDDING_BACKEND="lsa",
    SENTIMENT_BACKEND="sklearn",
    BACKGROUND_JOBS_ENABLED="false",
    RATE_LIMIT_ENABLED="false",
    TMDB_API_KEY="",
    TMDB_MODE="posters",
    TMDB_READ_ACCESS_TOKEN="",
    OMDB_API_KEY="",
    TVMAZE_ENABLED="false",
    WIKIDATA_ENABLED="false",
    SMTP_HOST="",
    ADMIN_EMAILS="",
)

from fastapi.testclient import TestClient  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.rate_limit import limiter  # noqa: E402
from app.database.base import Base  # noqa: E402
from app.database.session import get_engine, new_session, reset_engine  # noqa: E402
from app.ml.catalog import get_catalog, invalidate_catalog  # noqa: E402
from app.ml.embeddings import reset_embedders  # noqa: E402
from app.ml.sentiment.classifier import set_classifier  # noqa: E402
from app.models.metadata import Title  # noqa: E402
from app.providers.provider_factory import set_providers  # noqa: E402
from app.services.metadata_service import MetadataService  # noqa: E402
from app.services.recommendation_service import clear_caches  # noqa: E402
from app.tests.catalog_fixture import test_titles  # noqa: E402

HEADERS = {"X-Requested-With": "tests"}
PASSWORD = "correct-horse-7"


class StubSentiment:
    """TEST DOUBLE: deterministic word counting, only for exercising the pipeline."""

    backend = "stub"
    name = "test-stub"
    languages = {"en"}
    POSITIVE = set("great superb excellent gripping brilliant gorgeous loved love amazing "
                   "wonderful stunning unforgettable clever sharp astonishing good".split())
    NEGATIVE = set("bad boring slow drags dragged thin weak awful terrible lazy mess wooden "
                   "cheap tedious disappointing confusing hated flat rushed".split())

    def predict(self, texts):
        out = np.zeros((len(texts), 5))
        for row, text in enumerate(texts):
            words = re.findall(r"[a-z]+", text.lower())
            balance = sum(w in self.POSITIVE for w in words) - sum(
                w in self.NEGATIVE for w in words
            )
            column = 4 if balance >= 2 else 3 if balance == 1 else 2 if balance == 0 \
                else 1 if balance == -1 else 0
            out[row] = 0.02
            out[row, column] = 0.92
        return out


@pytest.fixture(autouse=True)
def isolated_app(tmp_path, monkeypatch):
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 't.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    get_settings.cache_clear()
    reset_engine()
    engine = get_engine()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    invalidate_catalog()
    clear_caches()
    reset_embedders()
    set_providers(None)
    set_classifier(StubSentiment())
    limiter.reset()
    (get_settings().models_dir / "lsa.joblib").unlink(missing_ok=True)
    yield
    reset_engine()
    get_settings.cache_clear()
    set_classifier(None)


@pytest.fixture
def db():
    session = new_session()
    yield session
    session.rollback()
    session.close()


@pytest.fixture
def titles(db) -> dict[str, int]:
    """Load the invented catalogue; returns ``{name: id}``."""
    MetadataService(db).upsert_many(test_titles())
    return {t.title: t.id for t in db.query(Title)}


@pytest.fixture
def catalog(db, titles):
    return get_catalog(db, force=True)


@pytest.fixture
def app():
    from app.main import create_app

    return create_app()


def make_client(app) -> TestClient:
    return TestClient(app, headers=HEADERS, raise_server_exceptions=False)


@pytest.fixture
def client(app):
    with make_client(app) as test_client:
        yield test_client


def register(client: TestClient, email: str = "viewer@example.com", name: str = "Viewer") -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": PASSWORD, "display_name": name},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def user_client(client):
    register(client)
    return client


def ok(response, status: int = 200):
    assert response.status_code == status, f"{response.status_code}: {response.text[:600]}"
    return response.json() if response.content else None
