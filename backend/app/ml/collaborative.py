"""Collaborative filtering: item-item neighbours plus implicit-feedback ALS.

Only anonymous aggregate signals are used. The component reports itself
unavailable until enough users have enough opinions, and the hybrid ranker then
redistributes its weight.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

MIN_POSITIVE_PER_USER = 5
MIN_ITEM_SUPPORT = 2


@dataclass
class CollaborativeResult:
    available: bool
    reason: str = ""
    scores: dict[int, float] = field(default_factory=dict)  # title id -> [0, 1]
    neighbours: dict[int, list[int]] = field(default_factory=dict)  # -> liked title ids


class CollaborativeModel:
    def __init__(
        self,
        user_signals: dict[int, dict[int, float]],
        *,
        min_users: int = 5,
        factors: int = 16,
        regularisation: float = 0.1,
        alpha: float = 15.0,
        iterations: int = 12,
        seed: int = 13,
    ):
        self.users = sorted(user_signals)
        self.items = sorted({t for signals in user_signals.values() for t in signals})
        self.user_index = {u: i for i, u in enumerate(self.users)}
        self.item_index = {t: i for i, t in enumerate(self.items)}
        self.matrix = np.zeros((len(self.users), len(self.items)))
        for user, signals in user_signals.items():
            for title, value in signals.items():
                self.matrix[self.user_index[user], self.item_index[title]] = value
        active = int(((self.matrix > 0).sum(axis=1) >= MIN_POSITIVE_PER_USER).sum())
        self.available = active >= min_users and len(self.items) >= 2
        self.reason = "" if self.available else (
            f"Needs {min_users} users with {MIN_POSITIVE_PER_USER}+ liked titles "
            f"(currently {active})."
        )
        self.params = (factors, regularisation, alpha, iterations, seed)

    def _item_similarity(self, matrix: np.ndarray) -> np.ndarray:
        positive = np.clip(matrix, 0, None)
        dot = positive.T @ positive
        norms = np.sqrt(np.diag(dot))
        denominator = np.outer(norms, norms)
        similarity = np.divide(dot, denominator, out=np.zeros_like(dot), where=denominator > 0)
        present = (positive > 0).astype(float)
        common = present.T @ present
        similarity *= common / (common + 2.0)  # shrink thinly supported pairs
        np.fill_diagonal(similarity, 0.0)
        return similarity

    def _als(self, matrix: np.ndarray) -> np.ndarray:
        factors, regularisation, alpha, iterations, seed = self.params
        users, items = matrix.shape
        factors = max(1, min(factors, users, items))
        rng = np.random.default_rng(seed)
        x = rng.normal(0, 0.1, (users, factors))
        y = rng.normal(0, 0.1, (items, factors))
        preference = (matrix > 0).astype(float)
        confidence = alpha * np.abs(matrix)  # negatives are confident zeros
        identity = regularisation * np.eye(factors)

        def solve(fixed, preferences, confidences):
            gram = fixed.T @ fixed + identity
            out = np.zeros((preferences.shape[0], factors))
            for row in range(preferences.shape[0]):
                seen = np.flatnonzero(confidences[row])
                part = fixed[seen]
                left = gram + part.T @ (confidences[row, seen][:, None] * part)
                right = part.T @ ((1 + confidences[row, seen]) * preferences[row, seen])
                out[row] = np.linalg.solve(left, right)
            return out

        for _ in range(iterations):
            x = solve(y, preference, confidence)
            y = solve(x, preference.T, confidence.T)
        return x @ y.T

    def predict(self, user_id: int) -> CollaborativeResult:
        if not self.available:
            return CollaborativeResult(False, self.reason)
        row = self.user_index.get(user_id)
        if row is None or not (self.matrix[row] > 0).any():
            return CollaborativeResult(False, "Like a few titles to unlock this signal.")
        mine = self.matrix[row]
        similarity = self._item_similarity(self.matrix)
        rated = np.flatnonzero(mine)
        weights = similarity[:, rated]
        totals = np.abs(weights).sum(axis=1)
        neighbourhood = np.divide(
            weights @ mine[rated], totals + 0.5, out=np.zeros(len(self.items)),
            where=totals > 0,
        )
        factorised = self._als(self.matrix)[row]
        others = np.delete(self.matrix, row, axis=0)
        support = (others > 0).sum(axis=0)
        candidates = np.flatnonzero((support >= MIN_ITEM_SUPPORT) & (mine == 0))
        if not len(candidates):
            return CollaborativeResult(False, "No overlapping titles yet.")

        def ranks(values):
            order = values.argsort(kind="stable").argsort(kind="stable")
            return order / max(len(values) - 1, 1)

        blended = 0.5 * ranks(neighbourhood[candidates]) + 0.5 * ranks(factorised[candidates])
        result = CollaborativeResult(True)
        for position, value in zip(candidates, blended, strict=True):
            # A title nobody similar liked should not look recommended.
            if neighbourhood[position] <= 0:
                value = min(value, 0.5)
            title = self.items[position]
            result.scores[title] = float(value)
            close = sorted(
                (r for r in rated if mine[r] > 0 and similarity[position, r] > 0),
                key=lambda r, p=position: similarity[p, r], reverse=True,
            )[:3]
            if close:
                result.neighbours[title] = [self.items[r] for r in close]
        return result
