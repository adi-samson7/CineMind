"""Refresh provider lists and metadata for titles being watched or saved."""

from __future__ import annotations

import _common  # noqa: F401

from app.database.session import session_scope
from app.workers.jobs import JOB_TYPES


def main() -> None:
    for job in ("sync_lists", "refresh_tracked", "analyze_sentiment", "cleanup"):
        with session_scope() as db:
            print(f"{job}: {JOB_TYPES[job](db, {})}")


if __name__ == "__main__":
    main()
