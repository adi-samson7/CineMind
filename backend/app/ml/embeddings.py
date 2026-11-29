"""Text embedding backends: sentence-transformers, with an LSA fallback."""

from __future__ import annotations

import hashlib
import logging
import threading

import joblib
import numpy as np
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfVectorizer

from app.core.config import get_settings
from app.ml.features import TitleRecord

logger = logging.getLogger(__name__)


def title_text(item: TitleRecord) -> str:
    parts = [item.title]
    if item.genre_names:
        parts.append("Genres: " + ", ".join(item.genre_names))
    if item.keywords:
        parts.append("Themes: " + ", ".join(item.keywords[:15]))
    parts.append(item.overview or "")
    return ". ".join(p for p in parts if p)[:2000]


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def normalise(vectors: np.ndarray) -> np.ndarray:
    vectors = np.asarray(vectors, dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=-1, keepdims=True)
    return np.divide(vectors, norms, out=np.zeros_like(vectors), where=norms > 0)


class TransformerEmbedder:
    kind = "transformer"

    def __init__(self, model_name: str, *, lazy: bool = False):
        self.name = model_name
        self._model = None
        self._load_lock = threading.Lock()
        if not lazy:
            self._load()

    def _load(self):
        with self._load_lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                try:  # prefer the local cache so startup works offline
                    self._model = SentenceTransformer(
                        self.name, device="cpu", local_files_only=True
                    )
                except Exception:
                    self._model = SentenceTransformer(self.name, device="cpu")
        return self._model

    @property
    def loaded(self) -> bool:
        return self._model is not None

    def encode(self, texts: list[str]) -> np.ndarray:
        return normalise(
            self._load().encode(texts, batch_size=64, show_progress_bar=False,
                                convert_to_numpy=True)
        )


def _available_locally(model_name: str) -> bool:
    """Package installed and weights cached: loading can safely wait until needed."""
    import importlib.util

    if importlib.util.find_spec("sentence_transformers") is None:
        return False
    try:
        from huggingface_hub import try_to_load_from_cache
    except ImportError:
        return False
    return isinstance(try_to_load_from_cache(model_name, "config.json"), str)


class LSAEmbedder:
    """TF-IDF followed by truncated SVD, fitted on the local catalogue."""

    kind = "lsa"

    def __init__(self, corpus: list[str]):
        path = get_settings().models_dir / "lsa.joblib"
        saved = None
        if path.is_file():
            try:
                saved = joblib.load(path)
            except Exception:
                logger.warning("Stored LSA model is unreadable; refitting.")
        # Refit once the catalogue has changed size materially.
        if saved and 0.75 <= len(corpus) / max(saved["documents"], 1) <= 1.25:
            self.vectorizer, self.svd, self.name = saved["vectorizer"], saved["svd"], saved["name"]
            return
        corpus = [t for t in corpus if t.strip()] or ["empty catalogue"]
        self.vectorizer = TfidfVectorizer(
            stop_words="english", ngram_range=(1, 2), max_features=40000, sublinear_tf=True
        )
        matrix = self.vectorizer.fit_transform(corpus)
        components = max(1, min(192, matrix.shape[0] - 1, matrix.shape[1] - 1))
        self.svd = TruncatedSVD(n_components=components, random_state=13).fit(matrix)
        digest = hashlib.sha256("".join(corpus).encode()).hexdigest()[:10]
        self.name = f"lsa-{components}-{digest}"
        joblib.dump(
            {"vectorizer": self.vectorizer, "svd": self.svd, "name": self.name,
             "documents": len(corpus)},
            path,
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        return normalise(self.svd.transform(self.vectorizer.transform(texts)))


_lock = threading.Lock()
_transformer: TransformerEmbedder | None = None
_transformer_error: str | None = None
_lsa: LSAEmbedder | None = None


def get_embedder(corpus_provider) -> TransformerEmbedder | LSAEmbedder:
    """``corpus_provider`` is only called if the LSA fallback needs fitting."""
    global _transformer, _transformer_error, _lsa
    settings = get_settings()
    backend = settings.embedding_backend.lower()
    with _lock:
        if backend != "lsa" and _transformer_error is None:
            if _transformer is None:
                try:
                    _transformer = TransformerEmbedder(
                        settings.embedding_model,
                        lazy=_available_locally(settings.embedding_model),
                    )
                except Exception as exc:  # missing package, model or network
                    _transformer_error = f"{type(exc).__name__}: {exc}"[:300]
                    logger.warning(
                        "Embedding model unavailable (%s); using LSA fallback.",
                        type(exc).__name__,
                    )
            if _transformer is not None:
                return _transformer
        if _lsa is None:
            _lsa = LSAEmbedder(corpus_provider())
        return _lsa


def embedding_status() -> dict:
    active = _transformer or _lsa
    return {
        "configured_backend": get_settings().embedding_backend,
        "active_backend": getattr(active, "kind", None),
        "model": getattr(active, "name", None),
        "fallback_reason": _transformer_error,
    }


def reset_embedders() -> None:
    global _transformer, _transformer_error, _lsa
    _transformer = _transformer_error = _lsa = None
