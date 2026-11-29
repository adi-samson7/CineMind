"""Offline evaluation with time-based splits (no future data leaks into training)."""

from __future__ import annotations

import math
from datetime import datetime

import numpy as np

from app.ml.catalog import Catalog
from app.ml.collaborative import CollaborativeModel
from app.ml.diversity import diversify, pairwise_similarity
from app.ml.hybrid_recommender import HybridRecommender
from app.ml.preference_learner import Interaction, title_signal
from app.ml.user_profile_builder import ExplicitPreferences, build_profile

MIN_SIGNALS = 8
MIN_POSITIVES = 3
HIDDEN_GEM_PERCENTILE = 0.5


def precision_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    return len(set(recommended[:k]) & relevant) / k if k else 0.0


def recall_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    return len(set(recommended[:k]) & relevant) / len(relevant) if relevant else 0.0


def ndcg_at_k(recommended: list[int], relevant: set[int], k: int) -> float:
    gain = sum(1 / math.log2(i + 2) for i, t in enumerate(recommended[:k]) if t in relevant)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return gain / ideal if ideal else 0.0


def intra_list_diversity(catalog: Catalog, positions: list[int]) -> float:
    if len(positions) < 2:
        return 0.0
    similarity = pairwise_similarity(catalog, positions)
    upper = similarity[np.triu_indices(len(positions), 1)]
    return float(1 - upper.mean())


def novelty(catalog: Catalog, positions: list[int]) -> float:
    """Mean self-information of popularity rank (higher = less obvious)."""
    if not positions:
        return 0.0
    return float(np.mean([-math.log2(max(catalog.popularity[p], 0.01)) for p in positions]))


def time_split(
    interactions: dict[int, Interaction], train_ratio: float = 0.75
) -> tuple[dict[int, Interaction], dict[int, Interaction], datetime] | None:
    """Order titles by their first action; later ones form the test set."""
    dated = [(min(i.timestamps.values()), t) for t, i in interactions.items() if i.timestamps]
    if len(dated) < MIN_SIGNALS:
        return None
    dated.sort()
    cut = int(len(dated) * train_ratio)
    train = {t: interactions[t] for _, t in dated[:cut]}
    test = {t: interactions[t] for _, t in dated[cut:]}
    return train, test, dated[cut][0]


def evaluate(
    catalog: Catalog,
    users: dict[int, tuple[dict[int, Interaction], ExplicitPreferences]],
    weights: dict[str, float],
    *,
    k: int = 10,
    min_users_cf: int = 5,
    half_life: float = 180.0,
) -> dict:
    """Compare popularity, content-only and hybrid ranking for eligible users."""
    splits = {}
    for user, (interactions, explicit) in users.items():
        split = time_split(interactions)
        if split is None:
            continue
        train, test, cutoff = split
        relevant = set()
        for title_id, interaction in test.items():
            signal = title_signal(interaction, cutoff, half_life)
            if signal and signal.value > 0.3 and title_id in catalog.index:
                relevant.add(title_id)
        positives = sum(
            1 for i in interactions.values()
            if (s := title_signal(i, cutoff, half_life)) and s.value > 0.3
        )
        if relevant and positives >= MIN_POSITIVES:
            splits[user] = (train, explicit, relevant, cutoff)

    systems = {
        "popularity": None,
        "content_only": {"content": 1.0, "quality": 0.0},
        "hybrid": weights,
    }
    report: dict = {"k": k, "eligible_users": len(splits), "catalog_size": len(catalog),
                    "systems": {}}
    if not splits:
        report["status"] = "insufficient_data"
        report["requirement"] = (
            f"Needs a user with {MIN_SIGNALS}+ rated or logged titles, including later "
            "positive ones to predict."
        )
        return report

    # Collaborative training may only see what happened before each user's cutoff.
    def signals_before(user_id: int, cutoff: datetime) -> dict[int, dict[int, float]]:
        out: dict[int, dict[int, float]] = {}
        for other, (interactions, _) in users.items():
            for title_id, interaction in interactions.items():
                if interaction.latest and interaction.latest >= cutoff:
                    continue
                signal = title_signal(interaction, cutoff, half_life)
                if signal:
                    out.setdefault(other, {})[title_id] = signal.value
        out[user_id] = {
            t: s.value for t, i in splits[user_id][0].items()
            if (s := title_signal(i, cutoff, half_life))
        }
        return out

    for name, system_weights in systems.items():
        metrics = {m: [] for m in ("precision", "recall", "ndcg", "diversity", "novelty",
                                   "hidden_gem_rate")}
        covered: set[int] = set()
        for user, (train, explicit, relevant, cutoff) in splits.items():
            profile = build_profile(catalog, train, explicit, cutoff, half_life)
            candidates = [
                p for p, item in enumerate(catalog.items) if item.id not in profile.excluded
            ]
            if system_weights is None:
                scores = catalog.popularity + 1e-3 * catalog.quality
                top = sorted(candidates, key=lambda p: -scores[p])[:k]
            else:
                collaborative = None
                if name == "hybrid":
                    collaborative = CollaborativeModel(
                        signals_before(user, cutoff), min_users=min_users_cf
                    ).predict(user)
                scored = HybridRecommender(system_weights).score(catalog, profile, collaborative)
                top = diversify(catalog, scored.final, candidates, k)
            ids = [catalog.items[p].id for p in top]
            covered.update(ids)
            metrics["precision"].append(precision_at_k(ids, relevant, k))
            metrics["recall"].append(recall_at_k(ids, relevant, k))
            metrics["ndcg"].append(ndcg_at_k(ids, relevant, k))
            metrics["diversity"].append(intra_list_diversity(catalog, top))
            metrics["novelty"].append(novelty(catalog, top))
            metrics["hidden_gem_rate"].append(
                float(np.mean([catalog.popularity[p] < HIDDEN_GEM_PERCENTILE for p in top]))
                if top else 0.0
            )
        summary = {m: round(float(np.mean(v)), 4) for m, v in metrics.items()}
        summary["coverage"] = round(len(covered) / max(len(catalog), 1), 4)
        report["systems"][name] = summary
    report["status"] = "ok"
    return report
