"""Sentence classifiers producing probabilities over five sentiment classes."""

from __future__ import annotations

import logging
import threading

import joblib
import numpy as np

from app.core.config import get_settings

logger = logging.getLogger(__name__)
LABELS = ("very_negative", "negative", "mixed", "positive", "very_positive")
SKLEARN_FILE = "sentiment_sklearn.joblib"
# Languages the default multilingual model was trained on. Only English is
# validated by this project; the others are reported as uncertain.
MULTILINGUAL = {
    "en", "hi", "zh", "es", "ar", "bn", "pt", "ru", "ja", "de", "ms", "te", "vi", "ko",
    "fr", "tr", "it", "pl", "uk", "tl", "nl",
}


def map_labels(raw: np.ndarray, names: list[str]) -> np.ndarray:
    """Convert a model's own label set (2, 3 or 5 classes) to the five classes."""
    cleaned = [n.lower().replace("_", " ").replace("-", " ").strip() for n in names]
    stars = {"1 star": 0, "2 stars": 1, "3 stars": 2, "4 stars": 3, "5 stars": 4}
    five = {"very negative": 0, "negative": 1, "neutral": 2, "mixed": 2, "positive": 3,
            "very positive": 4}
    out = np.zeros((len(raw), 5))
    if len(cleaned) == 5:
        indices = [stars.get(n, five.get(n, i)) for i, n in enumerate(cleaned)]
        for source, target in enumerate(indices):
            out[:, target] += raw[:, source]
        return out
    negative = next((i for i, n in enumerate(cleaned) if n.startswith("neg")), 0)
    positive = next((i for i, n in enumerate(cleaned) if n.startswith("pos")), len(cleaned) - 1)
    neutral = next((i for i, n in enumerate(cleaned) if n.startswith(("neu", "mix"))), None)
    for column, (strong, mild) in ((negative, (0, 1)), (positive, (4, 3))):
        probability = raw[:, column]
        # Confidence beyond 0.5 is read as intensity.
        intensity = np.clip((probability - 0.75) / 0.25, 0, 1)
        out[:, strong] += probability * intensity
        out[:, mild] += probability * (1 - intensity)
    if neutral is not None:
        out[:, 2] += raw[:, neutral]
    return out


class TransformerSentiment:
    backend = "transformer"

    def __init__(self, model_name: str):
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        def load(loader, **kwargs):
            try:  # prefer the local cache so analysis works offline
                return loader.from_pretrained(model_name, local_files_only=True, **kwargs)
            except OSError:
                return loader.from_pretrained(model_name, **kwargs)

        self.torch = torch
        self.tokenizer = load(AutoTokenizer)
        self.model = load(AutoModelForSequenceClassification).eval()
        config = self.model.config
        self.label_names = [config.id2label[i] for i in range(config.num_labels)]
        self.name = model_name

    @property
    def languages(self) -> set[str]:
        name = self.name.lower()
        return MULTILINGUAL if "multilingual" in name or "xlm" in name else {"en"}

    def predict(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        if not texts:
            return np.zeros((0, 5))
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        raw = np.zeros((len(texts), len(self.label_names)))
        for start in range(0, len(order), batch_size):
            chunk = order[start : start + batch_size]
            encoded = self.tokenizer(
                [texts[i] for i in chunk], padding=True, truncation=True, max_length=256,
                return_tensors="pt",
            )
            with self.torch.inference_mode():
                logits = self.model(**encoded).logits
            raw[chunk] = self.torch.softmax(logits, dim=-1).numpy()
        return map_labels(raw, self.label_names)


class SklearnSentiment:
    """TF-IDF + logistic regression trained by ``scripts/train_models.py``."""

    backend = "sklearn"
    languages = {"en"}

    def __init__(self, path):
        saved = joblib.load(path)
        self.pipeline = saved["pipeline"]
        self.name = saved["name"]

    def predict(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 5))
        raw = self.pipeline.predict_proba(texts)
        out = np.zeros((len(texts), 5))
        for column, label in enumerate(self.pipeline.classes_):
            out[:, int(label)] = raw[:, column]
        return out


_lock = threading.Lock()
_classifier = None
_errors: dict[str, str] = {}


def get_classifier():
    """Best available classifier, or ``None`` (analysis is then reported unavailable)."""
    global _classifier
    settings = get_settings()
    backend = settings.sentiment_backend.lower()
    with _lock:
        if _classifier is not None:
            return _classifier
        if backend in ("auto", "transformer") and "transformer" not in _errors:
            try:
                _classifier = TransformerSentiment(settings.sentiment_model)
                return _classifier
            except Exception as exc:
                _errors["transformer"] = f"{type(exc).__name__}: {exc}"[:300]
                logger.warning("Sentiment model unavailable (%s).", type(exc).__name__)
        path = settings.models_dir / SKLEARN_FILE
        if backend in ("auto", "sklearn") and path.is_file():
            try:
                _classifier = SklearnSentiment(path)
                return _classifier
            except Exception as exc:
                _errors["sklearn"] = f"{type(exc).__name__}: {exc}"[:300]
        return None


def set_classifier(classifier) -> None:
    """Inject a classifier (tests)."""
    global _classifier
    _classifier = classifier
    _errors.clear()


def sentiment_status() -> dict:
    return {
        "configured_backend": get_settings().sentiment_backend,
        "active_backend": getattr(_classifier, "backend", None),
        "model": getattr(_classifier, "name", None),
        "errors": dict(_errors),
    }
