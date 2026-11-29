"""In-memory index of the local catalogue shared by all recommenders.

Embeddings and trait scores are persisted and only recomputed when a title's
text changes; the sparse feature matrix is rebuilt when the catalogue changes.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.base import utcnow
from app.database.session import session_scope
from app.database.vector_store import sync_vectors
from app.ml import embeddings as emb
from app.ml.features import FeatureSpace, TitleRecord
from app.ml.traits import (
    METHOD_VERSION,
    TRAIT_IDS,
    TRAITS,
    score_traits,
    semantic_trait_closeness,
)
from app.models import metadata as m
from app.models.ml import TitleEmbedding, TitleTrait
from app.models.sentiment import ExternalReview
from app.providers.metadata_normalizer import CANONICAL_GENRES

logger = logging.getLogger(__name__)
WRITER_JOBS = {"Writer", "Screenplay", "Story", "Novel"}
MIN_REBUILD_SECONDS = 20.0
MIN_VOTE_PRIOR = 100.0
# From this size a rebuild takes long enough to run behind the previous index.
BACKGROUND_REBUILD_SIZE = 5000


def load_records(db: Session) -> list[TitleRecord]:
    records: dict[int, TitleRecord] = {}
    rows = db.execute(
        select(m.Title, m.TVShow)
        .outerjoin(m.TVShow, m.TVShow.title_id == m.Title.id)
        .order_by(m.Title.id)
        .execution_options(populate_existing=False)
    )
    for title, show in rows:
        records[title.id] = TitleRecord(
            id=title.id, media_type=title.media_type, title=title.title,
            overview=title.overview or "", year=title.release_year,
            release_date=title.release_date, language=title.original_language,
            runtime=title.runtime_minutes, popularity=title.popularity or 0.0,
            popularity_source=title.popularity_source, vote_average=title.vote_average,
            vote_count=title.vote_count, status=title.status,
            certification=title.certification,
            seasons=show.number_of_seasons if show else None,
            series_type=show.series_type if show else None,
        )

    def pairs(statement):
        for row in db.execute(statement):
            if row[0] in records:
                yield records[row[0]], row

    for record, row in pairs(
        select(m.TitleGenre.title_id, m.Genre.name, m.Genre.slug, m.Genre.canonical)
        .join(m.Genre, m.Genre.id == m.TitleGenre.genre_id)
        .order_by(m.TitleGenre.title_id, m.Genre.slug)
    ):
        _, name, slug, canonical = row
        for genre in canonical or []:
            if genre not in record.genres:
                record.genres.append(genre)
                record.genre_names.append(CANONICAL_GENRES.get(genre, genre.title()))
        if not canonical:  # e.g. "Medical": still informative as a theme
            record.keywords.append(name.lower())
    for record, row in pairs(
        select(m.TitleCountry.title_id, m.TitleCountry.country_code)
    ):
        record.countries.append(row[1])
    for record, row in pairs(
        select(m.TitleKeyword.title_id, m.Keyword.name)
        .join(m.Keyword, m.Keyword.id == m.TitleKeyword.keyword_id)
        .order_by(m.TitleKeyword.title_id, m.Keyword.name)
    ):
        if row[1] not in record.keywords:
            record.keywords.append(row[1])
    for record, row in pairs(
        select(m.TitleCrew.title_id, m.Person.name, m.TitleCrew.job)
        .join(m.Person, m.Person.id == m.TitleCrew.person_id)
        .order_by(m.TitleCrew.title_id, m.TitleCrew.id)
    ):
        _, name, job = row
        target = (
            record.directors if job == "Director"
            else record.creators if job == "Creator"
            else record.writers if job in WRITER_JOBS
            else None
        )
        if target is not None and name not in target:
            target.append(name)
    for record, row in pairs(
        select(m.TitleCast.title_id, m.Person.name)
        .join(m.Person, m.Person.id == m.TitleCast.person_id)
        .order_by(m.TitleCast.title_id, m.TitleCast.cast_order, m.TitleCast.id)
    ):
        if len(record.cast) < 10 and row[1] not in record.cast:
            record.cast.append(row[1])
    for record, row in pairs(
        select(m.TitleProductionCompany.title_id, m.ProductionCompany.name)
        .join(m.ProductionCompany,
              m.ProductionCompany.id == m.TitleProductionCompany.company_id)
        .order_by(m.TitleProductionCompany.title_id, m.ProductionCompany.name)
    ):
        record.companies.append(row[1])
    return list(records.values())


def popularity_percentiles(items: list[TitleRecord]) -> np.ndarray:
    """Percentile within the same media type and provider scale."""
    groups: dict[tuple, list[int]] = defaultdict(list)
    for index, item in enumerate(items):
        groups[(item.media_type, item.popularity_source)].append(index)
    result = np.full(len(items), 0.5)
    for indices in groups.values():
        values = np.array([items[i].popularity for i in indices])
        order = np.sort(values)
        left = np.searchsorted(order, values, side="left")
        right = np.searchsorted(order, values, side="right")
        result[indices] = (left + right) / 2 / len(values)
    return result


def quality_scores(items: list[TitleRecord], popularity: np.ndarray) -> np.ndarray:
    """Bayesian-weighted rating blended with popularity; popularity only if unrated."""
    ratings = [i.vote_average for i in items if i.vote_average]
    votes = [i.vote_count for i in items if i.vote_count]
    mean = float(np.mean(ratings)) if ratings else 6.5
    # The floor stops a handful of votes outranking widely rated films in large catalogues.
    prior = max(float(np.median(votes)), MIN_VOTE_PRIOR) if votes else MIN_VOTE_PRIOR
    result = np.zeros(len(items))
    for index, item in enumerate(items):
        if item.vote_average:
            count = item.vote_count or prior  # unknown count: half-trust the rating
            weighted = (count * item.vote_average + prior * mean) / (count + prior)
            result[index] = 0.7 * np.clip((weighted - 4.5) / 4.0, 0, 1) + 0.3 * popularity[index]
        else:
            result[index] = 0.1 + 0.75 * popularity[index]
    return result


@dataclass
class Catalog:
    items: list[TitleRecord]
    index: dict[int, int]
    space: FeatureSpace
    embeddings: np.ndarray
    traits: np.ndarray
    trait_evidence: list[dict]
    popularity: np.ndarray
    quality: np.ndarray
    embedder: object
    signature: tuple = ()
    built_at: float = 0.0
    cache: dict = field(default_factory=dict)  # derived values, valid for this build

    def __len__(self) -> int:
        return len(self.items)

    def get(self, title_id: int) -> TitleRecord | None:
        position = self.index.get(title_id)
        return None if position is None else self.items[position]

    def trait_scores(self, position: int) -> dict[str, float]:
        """Treat the result as read-only: it is shared between callers."""
        known = self.cache.setdefault("trait_scores", {})
        scores = known.get(position)
        if scores is None:
            row = self.traits[position]
            scores = known[position] = {
                TRAIT_IDS[i]: float(row[i]) for i in np.flatnonzero(row)
            }
        return scores


def assemble_catalog(
    items: list[TitleRecord], embedder, vectors: np.ndarray,
    traits: list[tuple[dict, dict]],
) -> Catalog:
    """Construct a catalogue from already computed artefacts (also used by tests)."""
    popularity = popularity_percentiles(items)
    matrix = np.zeros((len(items), len(TRAIT_IDS)), dtype=np.float32)
    evidence = []
    for row, (scores, reasons) in enumerate(traits):
        for trait_id, value in scores.items():
            if trait_id in TRAIT_IDS:
                matrix[row, TRAIT_IDS.index(trait_id)] = value
        evidence.append(reasons)
    return Catalog(
        items=items, index={t.id: i for i, t in enumerate(items)}, space=FeatureSpace(items),
        embeddings=vectors, traits=matrix, trait_evidence=evidence, popularity=popularity,
        quality=quality_scores(items, popularity), embedder=embedder,
    )


def compute_traits(
    items: list[TitleRecord], embedder, vectors: np.ndarray, reference: np.ndarray,
    reviews: dict[int, list[str]] | None = None,
) -> list[tuple[dict, dict]]:
    closeness: list[dict] = [{} for _ in items]
    if embedder.kind == "transformer" and len(reference) >= 25 and len(items):
        prototypes = embedder.encode([t.prototype for t in TRAITS])
        closeness = semantic_trait_closeness(vectors, prototypes, reference)
    return [
        score_traits(item, (reviews or {}).get(item.id), closeness[i])
        for i, item in enumerate(items)
    ]


def _embeddings(db: Session, items: list[TitleRecord], embedder) -> tuple[np.ndarray, list[str]]:
    texts = [emb.title_text(i) for i in items]
    hashes = [emb.text_hash(t) for t in texts]
    stored = {
        row.title_id: row
        for row in db.scalars(
            select(TitleEmbedding).where(TitleEmbedding.model_name == embedder.name)
        )
    }
    missing = [
        i for i, item in enumerate(items)
        if item.id not in stored or stored[item.id].text_hash != hashes[i]
    ]
    fresh: dict[int, np.ndarray] = {}
    if missing:
        logger.info("Embedding %d titles with %s", len(missing), embedder.name)
        for start in range(0, len(missing), 256):
            chunk = missing[start : start + 256]
            for position, vector in zip(
                chunk, embedder.encode([texts[i] for i in chunk]), strict=True
            ):
                fresh[position] = vector
                row = stored.get(items[position].id) or TitleEmbedding(
                    title_id=items[position].id, model_name=embedder.name
                )
                row.vector, row.dim = vector.astype(np.float32).tobytes(), len(vector)
                row.text_hash, row.created_at = hashes[position], utcnow()
                db.add(row)
            sync_vectors(db, embedder.name, {items[i].id: fresh[i] for i in chunk})
            db.commit()
    vectors = [
        fresh[i] if i in fresh else np.frombuffer(stored[item.id].vector, dtype=np.float32)
        for i, item in enumerate(items)
    ]
    return (np.vstack(vectors) if vectors else np.zeros((0, 1), np.float32)), hashes


def _traits(db: Session, items, embedder, vectors, hashes) -> list[tuple[dict, dict]]:
    review_counts = dict(
        db.execute(
            select(ExternalReview.title_id, func.count()).group_by(ExternalReview.title_id)
        ).all()
    )
    method = f"{METHOD_VERSION}:{embedder.name}"[:150]
    keys = [
        emb.text_hash(f"{hashes[i]}|{method}|{review_counts.get(item.id, 0)}")
        for i, item in enumerate(items)
    ]
    stored = {row.title_id: row for row in db.scalars(select(TitleTrait))}
    stale = [
        i for i, item in enumerate(items)
        if item.id not in stored or stored[item.id].source_hash != keys[i]
    ]
    result: list[tuple[dict, dict] | None] = [
        (stored[item.id].traits, stored[item.id].evidence) if item.id in stored else None
        for item in items
    ]
    if stale:
        reviews: dict[int, list[str]] = defaultdict(list)
        ids = [items[i].id for i in stale if review_counts.get(items[i].id)]
        for start in range(0, len(ids), 500):
            for title_id, content in db.execute(
                select(ExternalReview.title_id, ExternalReview.content).where(
                    ExternalReview.title_id.in_(ids[start : start + 500])
                )
            ):
                reviews[title_id].append(content)
        computed = compute_traits(
            [items[i] for i in stale], embedder, vectors[stale], vectors, reviews
        )
        for position, (scores, evidence) in zip(stale, computed, strict=True):
            item_id = items[position].id
            row = stored.get(item_id) or TitleTrait(title_id=item_id)
            row.traits, row.evidence = scores, evidence
            row.method, row.source_hash, row.computed_at = method, keys[position], utcnow()
            db.add(row)
            result[position] = (scores, evidence)
        db.commit()
    return [r or ({}, {}) for r in result]


def _signature(db: Session) -> tuple:
    count, updated = db.execute(
        select(func.count(m.Title.id), func.max(m.Title.updated_at))
    ).one()
    reviews = db.scalar(select(func.count(ExternalReview.id)))
    return count, str(updated), reviews


_lock = threading.RLock()
_cache: Catalog | None = None
_rebuilding = False


def get_catalog(db: Session, *, require: int | None = None, force: bool = False) -> Catalog:
    """Return the cached index, rebuilding it when the catalogue has changed.

    ``require`` names a title id that must be present in the result.
    """
    global _cache
    with _lock:
        db.commit()  # never hold a write transaction while computing artefacts
        signature = _signature(db)
        current = _cache
        if current is not None and not force:
            missing = require is not None and require not in current.index
            same_count = current.signature[0] == signature[0]
            recently = time.monotonic() - current.built_at < MIN_REBUILD_SECONDS
            if not missing and (current.signature == signature or (same_count and recently)):
                return current
            if not missing and len(current) >= BACKGROUND_REBUILD_SIZE:
                _rebuild_in_background()
                return current
        _cache = _build(db)
        return _cache


def _build(db: Session) -> Catalog:
    signature = _signature(db)  # taken first, so later changes trigger another build
    items = load_records(db)
    embedder = emb.get_embedder(lambda: [emb.title_text(i) for i in items])
    vectors, hashes = _embeddings(db, items, embedder)
    traits = _traits(db, items, embedder, vectors, hashes)
    catalog = assemble_catalog(items, embedder, vectors, traits)
    catalog.signature, catalog.built_at = signature, time.monotonic()
    return catalog


def _rebuild_in_background() -> None:
    """Start one rebuild; callers keep using the previous index until it is ready."""
    global _rebuilding
    if _rebuilding:
        return
    _rebuilding = True
    previous = _cache

    def run() -> None:
        global _cache, _rebuilding
        try:
            with session_scope() as db:
                catalog = _build(db)
            with _lock:
                if _cache is previous:  # not invalidated or replaced meanwhile
                    _cache = catalog
        except Exception:
            logger.warning("Background index rebuild failed.", exc_info=True)
        finally:
            _rebuilding = False

    threading.Thread(target=run, name="catalog-rebuild", daemon=True).start()


def invalidate_catalog() -> None:
    global _cache
    with _lock:
        _cache = None
