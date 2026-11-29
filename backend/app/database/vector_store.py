"""Semantic nearest neighbours: pgvector when available, NumPy otherwise."""

from __future__ import annotations

import numpy as np
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

_support: dict[str, bool] = {}


def pgvector_enabled(db: Session) -> bool:
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return False
    key = str(bind.url)
    if key not in _support:
        columns = inspect(db.connection()).get_columns("title_embeddings")
        _support[key] = any(c["name"] == "embedding_vec" for c in columns)
    return _support[key]


def sync_vectors(db: Session, model_name: str, vectors: dict[int, np.ndarray]) -> None:
    """Mirror freshly computed embeddings into the pgvector column."""
    if not vectors or not pgvector_enabled(db):
        return
    db.flush()
    db.execute(
        text(
            "UPDATE title_embeddings SET embedding_vec = CAST(:vector AS vector) "
            "WHERE title_id = :title_id AND model_name = :model"
        ),
        [
            {"title_id": title_id, "model": model_name,
             "vector": "[" + ",".join(f"{v:.7f}" for v in vector) + "]"}
            for title_id, vector in vectors.items()
        ],
    )


def nearest_titles(db: Session, catalog, title_id: int, limit: int = 18) -> list[tuple[int, float]]:
    """Titles of the same type whose descriptions are closest in meaning."""
    position = catalog.index.get(title_id)
    if position is None:
        return []
    media = catalog.items[position].media_type
    if pgvector_enabled(db):
        dim = catalog.embeddings.shape[1]
        cast = f"::vector({int(dim)})"
        rows = db.execute(
            text(
                f"SELECT e.title_id, 1 - (e.embedding_vec{cast} <=> q.embedding_vec{cast}) "
                "FROM title_embeddings e "
                "JOIN title_embeddings q ON q.title_id = :title_id AND q.model_name = :model "
                "JOIN titles t ON t.id = e.title_id AND t.media_type = :media "
                "WHERE e.model_name = :model AND e.dim = :dim AND e.title_id <> :title_id "
                "AND e.embedding_vec IS NOT NULL AND q.embedding_vec IS NOT NULL "
                f"ORDER BY e.embedding_vec{cast} <=> q.embedding_vec{cast} LIMIT :limit"
            ),
            {"title_id": title_id, "model": catalog.embedder.name, "media": media,
             "dim": dim, "limit": limit},
        ).all()
        if rows:
            return [(int(i), float(s)) for i, s in rows]
    scores = catalog.embeddings @ catalog.embeddings[position]
    out = []
    for other in np.argsort(-scores, kind="stable"):
        if other == position or catalog.items[other].media_type != media:
            continue
        out.append((catalog.items[other].id, float(scores[other])))
        if len(out) >= limit:
            break
    return out
