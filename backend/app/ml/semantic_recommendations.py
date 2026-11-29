"""Meaning-based scoring from title embeddings.

Similarities are standardised against the catalogue because raw cosine values
differ widely between embedding models.
"""

from __future__ import annotations

import numpy as np

from app.ml.catalog import Catalog
from app.ml.user_profile_builder import UserProfile


def standardise(values: np.ndarray) -> np.ndarray:
    spread = float(values.std())
    return (values - np.median(values)) / spread if spread > 1e-6 else np.zeros_like(values)


def _neighbour_strength(catalog: Catalog, group: list[tuple[int, float]], top: int):
    positions = [p for p, _ in group]
    weights = np.array([w for _, w in group], dtype=np.float32)
    similarity = catalog.embeddings @ catalog.embeddings[positions].T
    similarity = similarity * (0.6 + 0.4 * weights / max(weights.max(), 1e-9))
    top = min(top, len(positions))
    return np.sort(similarity, axis=1)[:, -top:].mean(axis=1)


def semantic_scores(catalog: Catalog, profile: UserProfile) -> np.ndarray | None:
    parts: list[tuple[float, np.ndarray]] = []
    liked_raw = None
    if profile.liked:
        liked_raw = _neighbour_strength(catalog, profile.liked, 3)
        parts.append((0.75, standardise(liked_raw)))
    if profile.query_vector is not None:
        parts.append((0.25, standardise(catalog.embeddings @ profile.query_vector)))
    if not parts and not profile.disliked:
        return None
    if parts:
        total = sum(w for w, _ in parts)
        score = np.tanh(sum(w * v for w, v in parts) / total / 2.4)
    else:
        score = np.zeros(len(catalog))
    if profile.disliked:
        disliked_raw = _neighbour_strength(catalog, profile.disliked, 1)
        penalty = np.clip((standardise(disliked_raw) - 0.8) / 2.0, 0, 1)
        if liked_raw is not None:
            penalty = np.where(liked_raw > disliked_raw, 0.4 * penalty, penalty)
        score = score - 0.8 * penalty
    return np.clip(score, -1, 1)


def semantic_search(catalog: Catalog, text: str) -> np.ndarray:
    """Standardised closeness of every title to a free-text description."""
    if not text.strip() or not len(catalog):
        return np.zeros(len(catalog))
    vector = catalog.embedder.encode([text])[0]
    return standardise(catalog.embeddings @ vector)
