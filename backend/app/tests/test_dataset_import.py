import csv
from datetime import date

from sqlalchemy import func, select

from app.models.metadata import Title
from app.providers.metadata_normalizer import NormalizedTitle
from app.services.dataset_import import import_dataset
from app.services.metadata_service import MetadataService

COLUMNS = ["adult", "id", "imdb_id", "title", "overview", "release_date", "genres",
           "vote_average", "vote_count", "runtime"]


def row(**values):
    base = {c: "" for c in COLUMNS} | {"adult": "False", "genres": "[]"}
    return base | values


def test_cleans_merges_and_never_duplicates(db, tmp_path):
    MetadataService(db).upsert_many([NormalizedTitle(
        media_type="movie", provider="wikidata", external_id="Q1", title="Kept",
        overview="From Wikipedia.", release_date=date(2001, 1, 1),
        external_ids={"imdb": "tt0000001"},
    )])
    rows = [
        row(id="1", imdb_id="tt0000001", title="Kept", overview="Dataset text.",
            release_date="2001-01-01", vote_average="8.0", vote_count="10"),
        row(id="2", imdb_id="tt0000002", title="New", overview="No overview found.",
            genres="[{'id': 18, 'name': 'Drama'}]", runtime="0.0", vote_average="0.0",
            vote_count="0"),
        row(id="2", imdb_id="tt0000002", title="New"),
        row(id="3", title=""),
        row(id="1997-08-20", title="Shifted"),
        row(id="4", title="Adult", adult="True"),
        row(id="5", title="Broken lists", genres="__import__('os')"),
    ]
    path = tmp_path / "movies_metadata.csv"
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    stats = import_dataset(db, path)
    assert stats == {"bad_id": 1, "no_title": 1, "adult": 1, "duplicate": 1,
                     "added": 2, "already_present": 1}
    assert db.scalar(select(func.count(Title.id))) == 3
    kept = db.scalar(select(Title).where(Title.title == "Kept"))
    assert kept.overview == "From Wikipedia." and kept.primary_provider == "wikidata"
    assert kept.vote_average == 8.0, "empty fields are filled"
    new = db.scalar(select(Title).where(Title.title == "New"))
    assert new.overview == "" and new.runtime_minutes is None and new.vote_average is None
    assert [g.name for g in new.genres] == ["Drama"]

    again = import_dataset(db, path)
    assert again["added"] == 0 and db.scalar(select(func.count(Title.id))) == 3
