"""Content-based scoring, title similarity and interaction-profile affinity."""

from __future__ import annotations

import numpy as np

from app.ml.catalog import Catalog
from app.ml.traits import PRESENT, TRAIT_BY_ID
from app.ml.user_profile_builder import UserProfile

PROFILE_NAMESPACE_WEIGHTS = {
    "genre": 0.30, "trait": 0.32, "kw": 0.12, "director": 0.08, "creator": 0.06,
    "writer": 0.04, "cast": 0.08, "lang": 0.08, "country": 0.04, "decade": 0.05,
    "runtime": 0.03, "series": 0.03, "cert": 0.02,
}


def _nearest(matrix, rows, weights: np.ndarray) -> np.ndarray:
    """Highest weighted cosine similarity of every title to any of ``rows``."""
    similarity = (matrix @ matrix[rows].T).toarray()
    scale = 0.6 + 0.4 * weights / max(weights.max(), 1e-9)
    return (similarity * scale).max(axis=1)


def content_scores(catalog: Catalog, profile: UserProfile) -> np.ndarray | None:
    """Similarity to what the user likes minus similarity to what they reject."""
    if not profile.positive_vector.any() and not profile.negative_vector.any():
        return None
    space = catalog.space
    positive = space.similarity_to(profile.positive_vector)
    negative = space.similarity_to(profile.negative_vector)
    raw = positive - 0.65 * negative
    if profile.disliked:
        rows = [p for p, _ in profile.disliked]
        near_bad = _nearest(space.matrix, rows, np.array([w for _, w in profile.disliked]))
        near_good = (
            _nearest(space.matrix, [p for p, _ in profile.liked],
                     np.array([w for _, w in profile.liked]))
            if profile.liked else np.zeros(len(catalog))
        )
        penalty = np.clip(near_bad - 0.12, 0, None)
        # Closer to something liked than to something disliked: penalise less.
        raw -= 1.1 * penalty * np.where(near_good > near_bad, 0.4, 1.0)
    # Scale against the closest title the user has *not* already reacted to, with
    # headroom so the signal does not saturate for a whole screen of results.
    unseen = np.ones(len(catalog), dtype=bool)
    unseen[[p for p, _ in profile.liked]] = False
    best = float(positive[unseen].max()) if unseen.any() else 0.0
    return np.clip(raw / (1.2 * max(best, 0.12)), -1, 1)


def profile_scores(catalog: Catalog, profile: UserProfile) -> np.ndarray | None:
    """Average learned affinity for each title's characteristics."""
    if not profile.affinity:
        return None
    result = np.zeros(len(catalog))
    for position in range(len(catalog)):
        grouped: dict[str, list[tuple[float, float]]] = {}
        for key, strength in catalog.space.maps[position].items():
            affinity = profile.affinity.get(key)
            if affinity:
                grouped.setdefault(key.split(":", 1)[0], []).append((affinity, strength))
        for trait_id, score in catalog.trait_scores(position).items():
            affinity = profile.affinity.get(f"trait:{trait_id}")
            if affinity and score >= PRESENT:
                grouped.setdefault("trait", []).append((affinity, score))
        total = 0.0
        for namespace, values in grouped.items():
            top = sorted(values, key=lambda v: abs(v[0] * v[1]), reverse=True)[:3]
            mean = sum(a * s for a, s in top) / len(top)
            total += PROFILE_NAMESPACE_WEIGHTS.get(namespace, 0.02) * mean
        result[position] = total
    return np.clip(1.9 * result, -1, 1)


def similarity_matrix(catalog: Catalog, rows: list[int], columns: list[int]) -> np.ndarray:
    """Blend of feature cosine and embedding cosine between two sets of titles."""
    features = (catalog.space.matrix[rows] @ catalog.space.matrix[columns].T).toarray()
    semantic = np.clip(catalog.embeddings[rows] @ catalog.embeddings[columns].T, 0, 1)
    return 0.55 * features + 0.45 * semantic


def similar_titles(
    catalog: Catalog, title_id: int, limit: int = 20, same_type: bool = True
) -> list[tuple[int, float]]:
    position = catalog.index.get(title_id)
    if position is None:
        return []
    scores = similarity_matrix(catalog, [position], list(range(len(catalog))))[0]
    media = catalog.items[position].media_type
    order = np.argsort(-scores, kind="stable")
    out = []
    for other in order:
        if other == position or (same_type and catalog.items[other].media_type != media):
            continue
        if scores[other] <= 0.02:
            break
        out.append((int(other), float(scores[other])))
        if len(out) >= limit:
            break
    return out


def shared_characteristics(catalog: Catalog, first: int, second: int, limit: int = 3) -> list[str]:
    """Concrete things two titles have in common, most distinctive first."""
    a, b = catalog.items[first], catalog.items[second]
    shared: list[str] = []
    for label, left, right in (
        ("director", a.directors, b.directors), ("creator", a.creators, b.creators)
    ):
        common = [p for p in left if p in right]
        if common:
            shared.append(f"{label} {common[0]}")
    traits_a, traits_b = catalog.trait_scores(first), catalog.trait_scores(second)
    traits = sorted(
        (t for t in traits_a
         if traits_a[t] >= PRESENT and traits_b.get(t, 0) >= PRESENT),
        key=lambda t: traits_a[t] * traits_b[t], reverse=True,
    )
    shared += [TRAIT_BY_ID[t].phrase for t in traits[:2]]
    keywords = [k for k in a.keywords if k in b.keywords]
    shared += [f"themes of {k}" for k in keywords[:2]]
    genres = [n for g, n in zip(a.genres, a.genre_names, strict=False) if g in b.genres]
    if genres:
        shared.append(" and ".join(genres[:2]).lower() + " elements")
    cast = [p for p in a.cast if p in b.cast]
    if cast:
        shared.append(f"actor {cast[0]}")
    return shared[:limit]
