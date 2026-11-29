"""Import the Kaggle movies_metadata.csv file, then rebuild the search index.

    python scripts/import_dataset.py              # looks in 'movies dataset/' first
    python scripts/import_dataset.py path/to/movies_metadata.csv

Run ``sync_posters`` afterwards to fetch posters.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import _common

from app.database.session import session_scope
from app.ml.catalog import get_catalog
from app.services.dataset_import import import_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    root = _common.BACKEND.parent
    default = next((p for p in (root / "movies dataset" / "movies_metadata.csv",
                                root / "movies_metadata.csv") if p.is_file()),
                   root / "movies_metadata.csv")
    parser.add_argument("file", nargs="?", type=Path, default=default)
    parser.add_argument("--limit", type=int, help="only the most-voted N films")
    args = parser.parse_args()
    if not args.file.is_file():
        print(f"File not found: {args.file}")
        return 1
    show = lambda message: print(message, flush=True)  # noqa: E731
    with session_scope() as db:
        print(import_dataset(db, args.file, args.limit, show))
    with session_scope() as db:
        print("Building the recommendation index (several minutes for large catalogues)...",
              flush=True)
        print(f"Index ready: {len(get_catalog(db, force=True))} titles.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
