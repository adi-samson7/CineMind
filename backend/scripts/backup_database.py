"""Back up the database to CINEMIND_HOME/backups (consistent even while running)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from _common import settings


def main() -> int:
    url = settings.sqlalchemy_url
    if not url.startswith("sqlite"):
        print("PostgreSQL: use  pg_dump --format=custom --file cinemind.dump <connection>")
        return 1
    source = url.split("///", 1)[1]
    directory = settings.home / "backups"
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"cinemind-{datetime.now():%Y%m%d-%H%M%S}.db"
    origin = sqlite3.connect(source)
    copy = sqlite3.connect(target)
    with copy:
        origin.backup(copy)
    origin.close()
    copy.close()
    print(f"Backup written to {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
