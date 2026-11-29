"""Create or upgrade the database schema: python scripts/initialize_database.py"""

from __future__ import annotations

from _common import BACKEND, settings
from alembic import command
from alembic.config import Config


def main() -> None:
    config = Config(str(BACKEND / "alembic.ini"))
    config.attributes["configure_logger"] = False
    command.upgrade(config, "head")
    target = settings.sqlalchemy_url
    if "@" in target:  # never print database credentials
        target = target.split("://")[0] + "://***@" + target.split("@", 1)[1]
    print(f"Database is up to date: {target}")


if __name__ == "__main__":
    main()
