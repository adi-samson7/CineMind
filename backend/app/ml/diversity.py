"""Diversity-aware ranking (maximal marginal relevance) and exploration picks."""

from __future__ import annotations

import math

import numpy as np

from app.ml.catalog import Catalog
from app.ml.hybrid_recommender import Scored
from app.ml.user_profile_builder import UserProfile


def pairwise_similarity(catalog: Catalog, positions: list[int]) -> np.ndarray:
    """Similarity on meaning, genre, makers and origin, in [0, 1]."""
    items = [catalog.items[p] for p in positions]
    vectors = catalog.embeddings[positions]
    result = 0.4 * np.clip(vectors @ vectors.T, 0, 1)
    for i, a in enumerate(items):
        for j in range(i + 1, len(items)):
            b = items[j]
            union = set(a.genres) | set(b.genres)
            value = 0.32 * (len(set(a.genres) & set(b.genres)) / len(union) if union else 0)
            if set(a.directors + a.creators) & set(b.directors + b.creators):
                value += 0.14
            value += 0.07 * (a.language == b.language and a.language is not None)
            value += 0.07 * (a.decade == b.decade and a.decade is not None)
            result[i, j] += value
            result[j, i] += value
    np.fill_diagonal(result, 1.0)
    return result


def diversify(
    catalog: Catalog,
    scores: np.ndarray,
    candidates: list[int],
    k: int,
    *,
    relevance_weight: float = 0.72,
    max_per_creator: int = 2,
    pool: int = 120,
) -> list[int]:
    """Greedy MMR selection from ``candidates`` (catalogue positions)."""
    ranked = sorted(candidates, key=lambda p: (-scores[p], catalog.items[p].id))[:pool]
    if not ranked:
        return []
    values = scores[ranked]
    span = float(values.max() - values.min()) or 1.0
    relevance = (values - values.min()) / span
    similarity = pairwise_similarity(catalog, ranked)
    chosen: list[int] = []
    creators: dict[str, int] = {}
    closest = np.zeros(len(ranked))
    available = np.ones(len(ranked), dtype=bool)
    while len(chosen) < k and available.any():
        gain = relevance_weight * relevance - (1 - relevance_weight) * closest
        gain[~available] = -np.inf
        index = int(np.argmax(gain))
        available[index] = False
        item = catalog.items[ranked[index]]
        makers = item.directors[:2] + item.creators[:2]
        if any(creators.get(m, 0) >= max_per_creator for m in makers):
            continue
        for maker in makers:
            creators[maker] = creators.get(maker, 0) + 1
        chosen.append(index)
        closest = np.maximum(closest, similarity[index])
    return [ranked[i] for i in chosen]


def exploration_candidates(
    catalog: Catalog, profile: UserProfile, scored: Scored, candidates: list[int]
) -> list[int]:
    """Well-regarded titles outside the user's habits but not against their dislikes."""
    if not candidates or not profile.has_evidence:
        return []
    familiar = catalog.space.similarity_to(profile.positive_vector)
    pool = np.array(candidates)
    familiar_limit = np.quantile(familiar[pool], 0.6)
    quality_floor = np.quantile(catalog.quality[pool], 0.6)
    favourite_genres = {
        key[6:] for key, _ in sorted(
            ((k, v) for k, v in profile.affinity.items() if k.startswith("genre:") and v > 0),
            key=lambda kv: kv[1], reverse=True,
        )[:3]
    }
    out = []
    for position in candidates:
        item = catalog.items[position]
        if familiar[position] > familiar_limit or catalog.quality[position] < quality_floor:
            continue
        if any(profile.affinity.get(f"genre:{g}", 0) < -0.12 for g in item.genres):
            continue
        negative = scored.components["content"][position]
        if not np.isnan(negative) and negative < 0.42:
            continue
        if item.genres and set(item.genres) <= favourite_genres:
            continue  # nothing about it is new to the user
        out.append(position)
    out.sort(key=lambda p: catalog.quality[p] + 0.35 * scored.final[p], reverse=True)
    return out


def recommend_list(
    catalog: Catalog,
    profile: UserProfile,
    scored: Scored,
    candidates: list[int],
    k: int,
    exploration_ratio: float,
) -> list[tuple[int, bool]]:
    """Diverse top picks with a few clearly flagged exploration slots."""
    explore_count = 0
    if exploration_ratio > 0 and k >= 5:
        explore_count = max(1, math.floor(k * exploration_ratio))
    main = diversify(catalog, scored.final, candidates, k)
    if not explore_count:
        return [(p, False) for p in main]
    taken = set(main[: k - explore_count])
    pool = [
        p for p in exploration_candidates(catalog, profile, scored, candidates) if p not in taken
    ]
    extras = diversify(catalog, catalog.quality, pool, explore_count, pool=40)
    result = [(p, False) for p in main if p not in extras][: k - len(extras)]
    # Spread exploration picks through the list instead of bunching them at the end.
    step = max(3, (len(result) + len(extras)) // (len(extras) + 1))
    for index, position in enumerate(extras):
        result.insert(min(len(result), (index + 1) * step), (position, True))
    return result[:k]
