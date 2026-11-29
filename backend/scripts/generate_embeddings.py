"""Compute embeddings and narrative traits for new or changed titles."""

from __future__ import annotations

import time

import _common  # noqa: F401

from app.database.session import session_scope
from app.ml.catalog import get_catalog
from app.ml.traits import PRESENT, TRAIT_BY_ID, TRAIT_IDS


def main() -> None:
    started = time.time()
    with session_scope() as db:
        catalog = get_catalog(db, force=True)
    print(f"{len(catalog)} titles, embeddings: {catalog.embedder.name} "
          f"({catalog.embeddings.shape[1]} dimensions), {time.time() - started:.1f}s")
    counts = (catalog.traits >= PRESENT).sum(axis=0)
    print("Titles per narrative trait:")
    for trait_id, count in sorted(zip(TRAIT_IDS, counts, strict=True), key=lambda t: -t[1]):
        print(f"  {TRAIT_BY_ID[trait_id].label:32} {int(count)}")


if __name__ == "__main__":
    main()
