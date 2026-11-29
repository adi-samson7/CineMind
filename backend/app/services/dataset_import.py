"""Imports the Kaggle "The Movies Dataset" file ``movies_metadata.csv``.

The dataset is a snapshot of TMDB metadata. Films already in the catalogue are
never duplicated: their data is kept and only empty fields are filled. Rows
without a usable id or title, adult titles and repeated ids are dropped. Missing
values stay empty.
"""

from __future__ import annotations

import ast
import csv
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.providers.metadata_normalizer import (
    NormalizedCompany,
    NormalizedTitle,
    parse_date,
    positive_int,
)
from app.services.metadata_service import MetadataService

SOURCE = "kaggle"
REQUIRED = {"id", "imdb_id", "title", "overview", "release_date", "genres"}
NO_OVERVIEW = {"no overview found.", "no overview", "no movie overview available.", "n/a"}
BATCH = 500
ANALYZE_EVERY = 10  # batches


def _text(value: str | None) -> str:
    return (value or "").strip()


def _number(value: str | None) -> float:
    try:
        number = float(value or 0)
    except ValueError:
        return 0.0
    return number if 0 <= number < float("inf") else 0.0


def _literal(value: str | None, kind: type):
    """The file stores lists and objects as Python literals."""
    try:
        parsed = ast.literal_eval(value or "")
    except (ValueError, SyntaxError, MemoryError, RecursionError):
        return kind()
    return parsed if isinstance(parsed, kind) else kind()


def _entries(value: str | None, key: str) -> list[dict]:
    return [e for e in _literal(value, list) if isinstance(e, dict) and e.get(key)]


def _to_title(row: dict) -> NormalizedTitle:
    tmdb_id = row["id"]
    external = {"tmdb": tmdb_id}
    if _text(row.get("imdb_id")).startswith("tt"):
        external["imdb"] = _text(row["imdb_id"])
    overview = _text(row.get("overview"))
    votes = int(_number(row.get("vote_count")))
    collection = _literal(row.get("belongs_to_collection"), dict)
    original = _text(row.get("original_title"))
    return NormalizedTitle(
        media_type="movie",
        provider=SOURCE,
        external_id=tmdb_id,
        title=_text(row["title"]),
        original_title=original or None,
        overview="" if overview.lower() in NO_OVERVIEW else overview,
        tagline=_text(row.get("tagline"))[:500] or None,
        original_language=_text(row.get("original_language"))[:8] or None,
        release_date=parse_date(_text(row.get("release_date"))),
        runtime=positive_int(_number(row.get("runtime"))),
        popularity=_number(row.get("popularity")),
        popularity_source=SOURCE,
        vote_average=_number(row.get("vote_average")) if votes else None,
        vote_count=votes or None,
        rating_source="tmdb" if votes else None,
        status=_text(row.get("status"))[:40] or None,
        homepage=_text(row.get("homepage"))[:600] or None,
        genres=[g["name"] for g in _entries(row.get("genres"), "name")],
        countries=[c["iso_3166_1"]
                   for c in _entries(row.get("production_countries"), "iso_3166_1")],
        companies=[NormalizedCompany(str(c["id"]), c["name"])
                   for c in _entries(row.get("production_companies"), "name") if c.get("id")],
        budget=positive_int(_number(row.get("budget"))),
        revenue=positive_int(_number(row.get("revenue"))),
        collection_id=str(collection["id"]) if collection.get("id") else None,
        collection_name=collection.get("name"),
        external_ids=external,
    )


def read_dataset(path: Path) -> tuple[list[NormalizedTitle], dict[str, int]]:
    """Cleaned, de-duplicated records plus a count of everything dropped."""
    dropped = {"bad_id": 0, "no_title": 0, "adult": 0, "duplicate": 0}
    csv.field_size_limit(10**7)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"Not a movies_metadata.csv file; missing: {sorted(missing)}")
        rows = []
        for row in reader:
            if not _text(row.get("id")).isdigit():
                dropped["bad_id"] += 1
            elif not _text(row.get("title")):
                dropped["no_title"] += 1
            elif _text(row.get("adult")).lower() == "true":
                dropped["adult"] += 1
            else:
                row["id"] = str(int(row["id"]))
                rows.append(row)
    # The copy with the most votes wins when an id is repeated.
    rows.sort(key=lambda r: -_number(r.get("vote_count")))
    seen: set[tuple[str, str]] = set()
    titles = []
    for row in rows:
        keys = {("tmdb", row["id"])}
        if _text(row.get("imdb_id")).startswith("tt"):
            keys.add(("imdb", _text(row["imdb_id"])))
        if keys & seen:
            dropped["duplicate"] += 1
            continue
        seen |= keys
        titles.append(_to_title(row))
    return titles, dropped


def import_dataset(
    db: Session, path: Path, limit: int | None = None,
    progress: Callable[[str], None] = lambda message: None,
) -> dict[str, int]:
    titles, stats = read_dataset(path)
    titles = titles[:limit]
    stats |= {"added": 0, "already_present": 0}
    service = MetadataService(db)
    # Without current statistics the duplicate check scans every film of that type.
    db.execute(text("ANALYZE"))
    db.commit()
    for start in range(0, len(titles), BATCH):
        for item in titles[start : start + BATCH]:
            existing = service.find_existing(item)
            if existing is None:
                service.upsert(item, with_relations=False)
                stats["added"] += 1
                continue
            stats["already_present"] += 1
            # TMDB records are left alone so their retention date is not extended.
            if existing.primary_provider not in ("tmdb", SOURCE):
                service.upsert(item, with_relations=False)
        db.commit()
        db.expunge_all()  # keep memory and flush time flat over a large file
        if start // BATCH % ANALYZE_EVERY == 0:
            db.execute(text("ANALYZE"))
            db.commit()
        service = MetadataService(db)
        progress(f"Imported {min(start + BATCH, len(titles))}/{len(titles)} rows")
    return stats
