"""Load titles from the configured providers.

    python scripts/import_metadata.py                      # starter catalogue
    python scripts/import_metadata.py --movies 800 --shows 400
    python scripts/import_metadata.py --search "Dark" --type tv
    python scripts/import_metadata.py --if-empty
"""

from __future__ import annotations

import argparse

from _common import settings
from sqlalchemy import func, select

from app.database.session import session_scope
from app.models.metadata import Title
from app.services.artwork_service import ArtworkService
from app.services.metadata_service import MetadataService


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--movies", type=int, default=500)
    parser.add_argument("--shows", type=int, default=250)
    parser.add_argument("--search", help="import titles matching this text")
    parser.add_argument("--type", choices=("movie", "tv"))
    parser.add_argument("--if-empty", action="store_true",
                        help="do nothing when titles already exist")
    args = parser.parse_args()
    with session_scope() as db:
        service = MetadataService(db)
        existing = db.scalar(select(func.count(Title.id)))
        if args.if_empty and existing:
            print(f"Catalogue already holds {existing} titles; skipping import.")
            return 0
        if args.search:
            titles, warnings = service.remote_search(args.search, args.type)
            for title in titles:
                service.ensure_details(title)
                print(f"  {title.media_type:5} {title.title} ({title.release_year})")
            for warning in warnings:
                print("  warning:", warning)
            return 0 if titles else 1
        if not settings.tmdb_metadata_enabled:
            print("TMDB is not the metadata provider. Series come from TVmaze.")
            if not (settings.wikidata_enabled and settings.wikimedia_contact):
                print("Movies are skipped: set WIKIMEDIA_CONTACT, or TMDB credentials, in .env "
                      "(see docs/DATA_PROVIDERS.md).")
        movies = 0 if args.type == "tv" else args.movies
        shows = 0 if args.type == "movie" else args.shows
        stats = service.preload(movies, shows, progress=lambda m: print(m, flush=True))
        ArtworkService(db).sync(progress=lambda m: print(m, flush=True))
        total = db.scalar(select(func.count(Title.id)))
        print(f"Imported {stats['movies']} movies and {stats['tv']} series. "
              f"Catalogue: {total} titles.")
        return 0 if total else 1


if __name__ == "__main__":
    raise SystemExit(main())
