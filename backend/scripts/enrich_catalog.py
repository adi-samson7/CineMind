"""Fill gaps from Wikidata: credits for films that have none, and films from 2018 on.

    python scripts/enrich_catalog.py              # both steps, then posters and index
    python scripts/enrich_catalog.py --credits    # only credits
    python scripts/enrich_catalog.py --recent     # only newer films

Safe to run again: only missing data is added and nothing is duplicated.
"""

from __future__ import annotations

import argparse

import _common  # noqa: F401

from app.database.session import session_scope
from app.ml.catalog import get_catalog
from app.services.artwork_service import ArtworkService
from app.services.enrichment import enrich_credits, import_recent_films


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--credits", action="store_true")
    parser.add_argument("--recent", action="store_true")
    parser.add_argument("--first-year", type=int, default=2018)
    args = parser.parse_args()
    both = not (args.credits or args.recent)
    show = lambda message: print(message, flush=True)  # noqa: E731
    if both or args.recent:
        with session_scope() as db:
            print("New films:", import_recent_films(db, args.first_year, progress=show))
    if both or args.credits:
        with session_scope() as db:
            print("Credits:", enrich_credits(db, progress=show))
    with session_scope() as db:
        print("Posters:", ArtworkService(db).sync(progress=show))
    with session_scope() as db:
        print("Building the recommendation index...", flush=True)
        print(f"Index ready: {len(get_catalog(db, force=True))} titles.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
