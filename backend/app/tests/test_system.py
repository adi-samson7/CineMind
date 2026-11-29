from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text

from app.core.config import BACKEND_ROOT, get_settings
from app.database.base import Base
from app.database.session import get_engine, session_scope
from app.models.infra import BackgroundJob
from app.models.ml import ModelEvaluationResult, PreferenceHistory, UserPreferenceVector
from app.tests.conftest import ok
from app.workers.jobs import JOB_TYPES, enqueue, run_next_job
from app.workers.scheduler import Scheduler


def alembic_config() -> Config:
    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.attributes["configure_logger"] = False
    return config


def test_migrations_match_models_and_reverse():
    engine = get_engine()
    Base.metadata.drop_all(engine)
    with engine.begin() as connection:
        connection.execute(text("DROP TABLE IF EXISTS alembic_version"))
    command.upgrade(alembic_config(), "head")
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_object": lambda o, name, *a: name not in (
                "embedding_vec", "ix_title_embeddings_vec", "alembic_version")},
        )
        differences = compare_metadata(context, Base.metadata)
    assert differences == [], differences
    command.downgrade(alembic_config(), "base")
    assert [t for t in inspect(get_engine()).get_table_names() if t != "alembic_version"] == []


def test_job_queue(db, titles):
    first = enqueue(db, "build_ml_artifacts", dedupe_key="a")
    assert enqueue(db, "build_ml_artifacts", dedupe_key="a").id == first.id
    db.commit()
    assert run_next_job() is True
    assert run_next_job() is False
    db.expire_all()
    job = db.get(BackgroundJob, first.id)
    assert job.status == "succeeded" and job.result["titles"] == len(titles)


def test_failing_job_is_retried_then_marked_failed(db, monkeypatch):
    def boom(_db, _payload):
        raise RuntimeError("boom")

    monkeypatch.setitem(JOB_TYPES, "cleanup", boom)
    job_id = enqueue(db, "cleanup").id
    db.commit()
    while run_next_job():
        pass
    db.expire_all()
    job = db.get(BackgroundJob, job_id)
    assert job.status == "failed" and job.attempts == 2 and "boom" in job.error


def test_scheduler_enqueues_periodic_work_once(titles):
    scheduler = Scheduler()
    scheduler.schedule_due()
    scheduler.schedule_due()
    with session_scope() as db:
        types = [j.job_type for j in db.scalars(select(BackgroundJob))]
    assert sorted(types) == sorted(set(types)) and "evaluate_models" in types


def test_every_job_runs(db, titles):
    for job_type in JOB_TYPES:
        if job_type == "preload_catalog":
            continue
        with session_scope() as session:
            assert isinstance(JOB_TYPES[job_type](session, {}), dict), job_type


def test_profile_persistence_and_performance(user_client, db, titles):
    items = ok(user_client.get("/api/recommendations", params={"limit": 20}))["items"]
    ok(user_client.put(f"/api/watchlist/{items[0]['id']}"))
    ok(user_client.put(f"/api/titles/{items[1]['id']}/feedback", json={"type": "disliked"}))
    ok(user_client.put(f"/api/ratings/{items[2]['id']}", json={"rating": 5}))
    performance = ok(user_client.get("/api/analytics/performance"))
    assert performance["overall"]["accepted"] == 2
    assert performance["overall"]["rejected"] == 1
    assert performance["model"]["calibration"]["fitted"] is False
    assert performance["offline_evaluation"] is None
    assert performance["model"]["collaborative_available"] is False

    report = ok(user_client.post("/api/analytics/evaluate"))
    assert report["report"]["status"] == "insufficient_data"
    assert report["calibration"]["fitted"] is False
    db.commit()
    assert db.scalar(select(ModelEvaluationResult)) is not None
    assert db.scalar(select(PreferenceHistory)) is not None
    assert {v.kind for v in db.scalars(select(UserPreferenceVector))} == {
        "semantic_positive", "semantic_negative"}


def test_error_envelope_and_security_headers(user_client):
    response = user_client.get("/api/does-not-exist")
    assert response.status_code == 404 and response.json()["error"]["code"] == "http_error"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    invalid = user_client.post("/api/compare", json={"title_ids": "x"})
    assert invalid.json()["error"]["code"] == "validation_error"


def test_production_requires_secret(monkeypatch):
    import pytest

    settings = get_settings()
    monkeypatch.setattr(settings, "secret_key", "")
    monkeypatch.setattr(settings, "app_env", "production")
    with pytest.raises(RuntimeError):
        settings.resolve_secret_key()
