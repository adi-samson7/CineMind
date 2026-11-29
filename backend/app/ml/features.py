"""Title feature representation used by content-based filtering.

Each namespace (genres, keywords, directors, ...) is IDF weighted and L2
normalised on its own, then scaled by a namespace weight, so a title with forty
keywords does not drown out its director. The concatenated row is normalised
again, making a dot product a cosine similarity.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer

NAMESPACE_WEIGHTS = {
    "genre": 1.0, "kw": 0.85, "director": 0.75, "creator": 0.7, "writer": 0.5,
    "cast": 0.45, "text": 0.8, "lang": 0.45, "country": 0.3, "decade": 0.25,
    "runtime": 0.15, "series": 0.15, "company": 0.2, "cert": 0.12,
}
IDF_NAMESPACES = {"kw", "director", "creator", "writer", "cast", "company", "genre"}


@dataclass
class TitleRecord:
    """Provider-independent view of a title used by every ML component."""

    id: int
    media_type: str
    title: str
    overview: str = ""
    year: int | None = None
    release_date: date | None = None
    language: str | None = None
    countries: list[str] = field(default_factory=list)
    genres: list[str] = field(default_factory=list)  # canonical slugs
    genre_names: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)
    directors: list[str] = field(default_factory=list)
    creators: list[str] = field(default_factory=list)
    writers: list[str] = field(default_factory=list)
    cast: list[str] = field(default_factory=list)  # billing order
    companies: list[str] = field(default_factory=list)
    runtime: int | None = None
    popularity: float = 0.0
    popularity_source: str | None = None
    vote_average: float | None = None
    vote_count: int | None = None
    seasons: int | None = None
    status: str | None = None
    series_type: str | None = None
    certification: str | None = None

    @property
    def decade(self) -> int | None:
        return self.year // 10 * 10 if self.year else None

    @property
    def runtime_bucket(self) -> str | None:
        if self.media_type != "movie" or not self.runtime:
            return None
        if self.runtime < 95:
            return "short"
        return "medium" if self.runtime <= 130 else "long"

    @property
    def series_kinds(self) -> list[str]:
        if self.media_type != "tv":
            return []
        status = (self.status or "").lower()
        ended = status in ("ended", "canceled", "cancelled")
        kinds = []
        if ended:
            kinds.append("completed")
        elif status in ("running", "returning series", "in production"):
            kinds.append("airing")
        if (self.series_type or "").lower() == "miniseries" or (ended and self.seasons == 1):
            kinds.append("limited")
        if self.seasons and self.seasons >= 4:
            kinds.append("long_running")
        return kinds


def feature_map(item: TitleRecord) -> dict[str, float]:
    """Feature key -> raw strength, for one title (text terms excluded)."""
    features: dict[str, float] = {}
    features.update({f"genre:{g}": 1.0 for g in item.genres})
    features.update({f"kw:{k}": 1.0 for k in item.keywords})
    features.update({f"director:{p}": 1.0 for p in item.directors})
    features.update({f"creator:{p}": 1.0 for p in item.creators})
    features.update({f"writer:{p}": 1.0 for p in item.writers})
    for order, person in enumerate(item.cast[:10]):
        features[f"cast:{person}"] = 1.0 / (1.0 + 0.18 * order)
    features.update({f"company:{c}": 1.0 for c in item.companies[:4]})
    if item.language:
        features[f"lang:{item.language}"] = 1.0
    features.update({f"country:{c}": 1.0 for c in item.countries[:3]})
    if item.decade:
        features[f"decade:{item.decade}"] = 1.0
    if item.certification:
        features[f"cert:{item.certification}"] = 1.0
    if item.runtime_bucket:
        features[f"runtime:{item.runtime_bucket}"] = 1.0
    features.update({f"series:{k}": 1.0 for k in item.series_kinds})
    return features


def _normalise_rows(matrix: sparse.csr_matrix) -> sparse.csr_matrix:
    norms = np.sqrt(np.asarray(matrix.multiply(matrix).sum(axis=1)).ravel())
    scale = np.divide(1.0, norms, out=np.zeros_like(norms), where=norms > 0)
    return sparse.diags(scale) @ matrix


class FeatureSpace:
    def __init__(self, items: list[TitleRecord]):
        self.maps = [feature_map(i) for i in items]
        count = max(len(items), 1)
        by_namespace: dict[str, Counter] = {}
        for features in self.maps:
            for key in features:
                by_namespace.setdefault(key.split(":", 1)[0], Counter())[key] += 1

        self.names: list[str] = []
        blocks: list[sparse.csr_matrix] = []
        for namespace, frequencies in by_namespace.items():
            vocabulary = {key: i for i, key in enumerate(sorted(frequencies))}
            rows, cols, values = [], [], []
            for row, features in enumerate(self.maps):
                for key, strength in features.items():
                    if key in vocabulary:
                        idf = (
                            np.log((1 + count) / (1 + frequencies[key])) + 1
                            if namespace in IDF_NAMESPACES else 1.0
                        )
                        rows.append(row)
                        cols.append(vocabulary[key])
                        values.append(strength * idf)
            block = sparse.csr_matrix((values, (rows, cols)), shape=(len(items), len(vocabulary)))
            blocks.append(_normalise_rows(block) * NAMESPACE_WEIGHTS.get(namespace, 0.2))
            self.names += list(vocabulary)

        text_block = self._text_block(items)
        if text_block is not None:
            matrix, terms = text_block
            blocks.append(matrix * NAMESPACE_WEIGHTS["text"])
            self.names += [f"text:{t}" for t in terms]

        if blocks:
            self.matrix = _normalise_rows(sparse.hstack(blocks, format="csr")).tocsr()
        else:
            self.matrix = sparse.csr_matrix((len(items), 1))

    @staticmethod
    def _text_block(items):
        corpus = [i.overview or "" for i in items]
        if sum(bool(t.strip()) for t in corpus) < 2:
            return None
        vectorizer = TfidfVectorizer(
            stop_words="english", max_features=20000, sublinear_tf=True,
            min_df=2 if len(items) > 50 else 1, max_df=0.5 if len(items) > 20 else 1.0,
        )
        try:
            matrix = vectorizer.fit_transform(corpus)
        except ValueError:
            return None
        return matrix.tocsr(), vectorizer.get_feature_names_out()

    def similarity_to(self, vector: np.ndarray) -> np.ndarray:
        return np.asarray(self.matrix @ vector).ravel()

    def rows(self, indices: list[int]) -> sparse.csr_matrix:
        return self.matrix[indices]

    def weighted_vector(self, indices: list[int], weights: list[float]) -> np.ndarray:
        """L2-normalised weighted sum of title rows (a taste vector)."""
        if not indices:
            return np.zeros(self.matrix.shape[1])
        vector = np.asarray(
            self.matrix[indices].T @ np.asarray(weights, dtype=float)
        ).ravel()
        norm = np.linalg.norm(vector)
        return vector / norm if norm else vector
