from logging.config import fileConfig

from alembic import context

import app.models  # noqa: F401  (registers tables)
from app.core.config import get_settings
from app.database.base import Base, UTCDateTime
from app.database.session import build_engine

config = context.config
if config.config_file_name and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False


def include_object(obj, name, type_, reflected, compare_to):
    # The pgvector column is managed by a hand-written, PostgreSQL-only migration.
    return name not in ("embedding_vec", "ix_title_embeddings_vec")


def run_migrations() -> None:
    url = config.get_main_option("sqlalchemy.url") or get_settings().sqlalchemy_url
    options = {
        "target_metadata": target_metadata, "render_item": render_item,
        "include_object": include_object, "compare_type": True,
    }
    if context.is_offline_mode():
        context.configure(url=url, literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = build_engine(url)
    with engine.connect() as connection:
        context.configure(
            connection=connection, render_as_batch=connection.dialect.name == "sqlite",
            **options,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


run_migrations()
