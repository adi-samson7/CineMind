"""Weighted combination of the recommendation signals.

Each component is expressed in [0, 1] (0.5 = neutral). Unavailable components
are removed per candidate and the remaining weights renormalised. While a
profile is young, quality and popularity carry more weight.

The match score is ``sigmoid(a * (score - b))``. It is an internal estimate of
preference fit, not a probability of enjoyment. Default ``a`` and ``b`` are
replaced by a logistic fit once enough rated recommendations exist.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from sklearn.linear_model import LogisticRegression

from app.ml.catalog import Catalog
from app.ml.collaborative import CollaborativeResult
from app.ml.content_based import content_scores, profile_scores
from app.ml.semantic_recommendations import semantic_scores
from app.ml.user_profile_builder import UserProfile

COMPONENTS = ("content", "profile", "semantic", "collaborative", "quality")
DEFAULT_CALIBRATION = (8.0, 0.63)
OFF_TYPE_PENALTY = 0.07
MIN_CALIBRATION_SAMPLES = 30


@dataclass
class Scored:
    final: np.ndarray
    match: np.ndarray | None
    components: dict[str, np.ndarray]  # NaN where unavailable
    weights: dict[str, float]
    collaborative: CollaborativeResult = field(
        default_factory=lambda: CollaborativeResult(False)
    )

    def breakdown(self, position: int) -> dict[str, float]:
        return {
            name: round(float(values[position]), 3)
            for name, values in self.components.items()
            if not np.isnan(values[position])
        }


def match_from_score(scores, calibration=DEFAULT_CALIBRATION) -> np.ndarray:
    slope, midpoint = calibration
    probability = 1 / (1 + np.exp(-slope * (np.asarray(scores) - midpoint)))
    return np.clip(np.rint(probability * 100), 1, 99).astype(int)


def fit_calibration(samples: list[tuple[float, bool]]) -> tuple[float, float] | None:
    """Logistic fit of "did the user like it" on the recommendation score."""
    if len(samples) < MIN_CALIBRATION_SAMPLES:
        return None
    scores = np.array([[s] for s, _ in samples])
    labels = np.array([int(liked) for _, liked in samples])
    if labels.sum() < 5 or (1 - labels).sum() < 5:
        return None
    model = LogisticRegression(C=10.0).fit(scores, labels)
    slope = float(model.coef_[0, 0])
    if slope <= 0.5:  # scores not yet predictive: keep the default mapping
        return None
    slope = min(slope, 25.0)
    return slope, float(-model.intercept_[0] / model.coef_[0, 0])


class HybridRecommender:
    def __init__(self, weights: dict[str, float], calibration=DEFAULT_CALIBRATION):
        self.weights = weights
        self.calibration = calibration

    def effective_weights(self, maturity: float) -> dict[str, float]:
        weights = {
            name: value * (0.7 + 0.3 * maturity)
            for name, value in self.weights.items() if name != "quality"
        }
        # Enough weight to give sensible starts, never enough to drown stated taste.
        weights["quality"] = self.weights.get("quality", 0.1) + (1 - maturity) * 0.15
        return weights

    def score(
        self,
        catalog: Catalog,
        profile: UserProfile,
        collaborative: CollaborativeResult | None = None,
    ) -> Scored:
        size = len(catalog)
        unavailable = np.full(size, np.nan)

        def unit(values):
            return unavailable.copy() if values is None else (values + 1) / 2

        collaborative = collaborative or CollaborativeResult(False)
        cf = unavailable.copy()
        if collaborative.available:
            for title_id, value in collaborative.scores.items():
                position = catalog.index.get(title_id)
                if position is not None:
                    cf[position] = value
        components = {
            "content": unit(content_scores(catalog, profile)),
            "profile": unit(profile_scores(catalog, profile)),
            "semantic": unit(semantic_scores(catalog, profile)),
            "collaborative": cf,
            "quality": catalog.quality.copy(),
        }
        weights = self.effective_weights(profile.maturity)
        numerator = np.zeros(size)
        denominator = np.zeros(size)
        for name, values in components.items():
            present = ~np.isnan(values)
            numerator[present] += weights.get(name, 0) * values[present]
            denominator[present] += weights.get(name, 0)
        final = np.divide(
            numerator, denominator, out=np.zeros(size), where=denominator > 0
        )
        # Stated taste for mainstream (+) or lesser-known (-) titles.
        mainstream = profile.explicit.style.get("mainstream", 0.0)
        if mainstream:
            final = final + 0.08 * mainstream * (catalog.popularity - 0.5)
        wanted = profile.explicit.content_type
        if wanted in ("movie", "tv"):
            off = np.array([i.media_type != wanted for i in catalog.items])
            final = final - OFF_TYPE_PENALTY * off
        match = match_from_score(final, self.calibration) if profile.has_evidence else None
        total = sum(weights.get(n, 0) for n, v in components.items() if (~np.isnan(v)).any())
        used = {
            n: round(weights.get(n, 0) / total, 3) if total and (~np.isnan(v)).any() else 0.0
            for n, v in components.items()
        }
        return Scored(final, match, components, used, collaborative)
