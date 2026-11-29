"""TEST ONLY: load the invented catalogue and reviews used by browser tests.

Refuses to run against anything but a throwaway test database.
"""

from __future__ import annotations

import os

from _common import settings

from app.database.session import session_scope
from app.providers.metadata_normalizer import NormalizedReview
from app.services.metadata_service import MetadataService
from app.services.review_ingestion import ingest_reviews
from app.tests.catalog_fixture import test_titles

REVIEWS = [
    "The story is gripping and the acting is superb. I loved how patiently it builds.",
    "Gorgeous cinematography and an unforgettable score. A brilliant piece of work.",
    "The performances are excellent but the pacing drags badly in the middle.",
    "I expected much more. The writing is lazy and the ending is a rushed mess.",
    "Great characters, sharp dialogue and a wonderful ending.",
    "Visually stunning, although the plot is confusing at times.",
]


def main() -> int:
    if os.environ.get("CINEMIND_IGNORE_ENV_FILE") != "1" or "e2e" not in settings.sqlalchemy_url:
        print("Refusing to seed: this script is only for the temporary browser-test database.")
        return 1
    with session_scope() as db:
        titles = MetadataService(db).upsert_many(test_titles())
        target = next(t for t in titles if t.title == "Paper Memory")
        ingest_reviews(
            db, target.id,
            [NormalizedReview("test-fixture", f"r{i}", f"Test reviewer {i}", text)
             for i, text in enumerate(REVIEWS, 1)],
        )
    print(f"Seeded {len(titles)} invented test titles.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
