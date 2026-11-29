"""Optional: add IMDb ratings from the official non-commercial datasets.

Licence: personal and non-commercial use only, no redistribution. Read
https://developer.imdb.com/non-commercial-datasets/ before running this.

    python scripts/import_imdb_ratings.py --accept-imdb-terms
"""

from __future__ import annotations

import argparse
import csv
import gzip

import httpx
from _common import settings
from sqlalchemy import select

from app.database.session import session_scope
from app.models.metadata import Title, TitleExternalId

URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--accept-imdb-terms", action="store_true",
                        help="confirm personal, non-commercial use")
    if not parser.parse_args().accept_imdb_terms:
        parser.print_help()
        return 1
    path = settings.data_dir / "imdb-title.ratings.tsv.gz"
    with httpx.stream("GET", URL, timeout=120, follow_redirects=True) as response:
        response.raise_for_status()
        with open(path, "wb") as handle:
            for chunk in response.iter_bytes():
                handle.write(chunk)
    with session_scope() as db:
        wanted: dict[str, list[int]] = {}
        for external, title_id in db.execute(
            select(TitleExternalId.external_id, TitleExternalId.title_id)
            .where(TitleExternalId.provider == "imdb")
        ):
            wanted.setdefault(external, []).append(title_id)
        updated = 0
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for row in csv.DictReader(handle, delimiter="\t"):
                for title_id in wanted.get(row["tconst"], []):
                    title = db.get(Title, title_id)
                    title.imdb_rating = float(row["averageRating"])
                    title.imdb_votes = int(row["numVotes"])
                    updated += 1
    path.unlink(missing_ok=True)
    print(f"IMDb ratings added to {updated} of {len(wanted)} titles with IMDb ids.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
