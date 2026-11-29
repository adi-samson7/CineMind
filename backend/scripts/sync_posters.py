"""Fetch missing or ageing posters: TMDB first, then Wikidata."""

from __future__ import annotations

from _common import settings

from app.database.session import session_scope
from app.services.artwork_service import ArtworkService


def main() -> int:
    if not settings.tmdb_configured:
        print("No TMDB key in .env; only Wikidata posters will be looked for.")
    with session_scope() as db:
        stats = ArtworkService(db).sync(progress=lambda m: print(m, flush=True))
    print(stats)
    return 1 if stats.get("failed") and not stats.get("checked") else 0


if __name__ == "__main__":
    raise SystemExit(main())
