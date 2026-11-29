"""Review text normalisation, duplicate detection, language and sentence handling."""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata

from langdetect import DetectorFactory, detect_langs
from langdetect.lang_detect_exception import LangDetectException
from nltk.tokenize.punkt import PunktSentenceTokenizer

DetectorFactory.seed = 0  # deterministic language detection
_tokenizer = PunktSentenceTokenizer()

_URL = re.compile(r"https?://\S+|www\.\S+")
_MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_TAG = re.compile(r"<[^>]+>")
_EMPHASIS = re.compile(r"(\*\*|__|\*|_|~~|`)(?=\S)(.+?)(?<=\S)\1", re.S)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f​﻿]")
# Contrast markers split a sentence into clauses that may carry opposite opinions.
_CLAUSE = re.compile(
    r"\s*(?:;|\bbut\b|\balthough\b|\bthough\b|\bhowever\b|\bwhereas\b|\byet\b|"
    r"\bwhile\b(?=\s+the\b)|\bexcept\b|\bunfortunately\b)\s*,?\s*",
    re.I,
)


def clean_review(text: str) -> str:
    text = unicodedata.normalize("NFC", html.unescape(text or ""))
    text = _MARKDOWN_LINK.sub(r"\1", text)
    text = _URL.sub(" ", _TAG.sub(" ", text))
    text = _EMPHASIS.sub(r"\2", text)
    text = _CONTROL.sub("", text)
    text = re.sub(r"([!?.])\1{3,}", r"\1\1\1", text)
    text = re.sub(r"^\s*(>|#+)\s*", "", text, flags=re.M)
    return re.sub(r"\s+", " ", text).strip()


def content_hash(text: str) -> str:
    canonical = "".join(c for c in text.casefold() if c.isalnum())
    return hashlib.sha256(canonical.encode()).hexdigest()


def detect_language(text: str) -> tuple[str, float]:
    """Return (ISO code, probability). Very short text is reported with low confidence."""
    letters = sum(c.isalpha() for c in text)
    if letters < 3:
        return "und", 0.0
    try:
        best = detect_langs(text[:3000])[0]
    except LangDetectException:
        return "und", 0.0
    language, probability = best.lang.split("-")[0], float(best.prob)
    # The detector is unreliable on a few words; plain ASCII English is common there.
    words = text.split()
    if len(words) < 6 and text.isascii():
        common = {"the", "a", "is", "was", "it", "this", "and", "of", "i", "very", "great",
                  "good", "bad", "movie", "film", "show", "not", "loved", "boring"}
        if common & {w.strip(".,!?").lower() for w in words}:
            return "en", 0.7
        return language, min(probability, 0.4)
    return language, probability


def split_sentences(text: str, max_chars: int = 600) -> list[str]:
    sentences: list[str] = []
    for sentence in _tokenizer.tokenize(text):
        for part in re.split(r"(?<=[।!?])\s+", sentence):
            part = part.strip()
            while len(part) > max_chars:
                cut = part.rfind(" ", 0, max_chars)
                cut = cut if cut > 0 else max_chars
                sentences.append(part[:cut])
                part = part[cut:].strip()
            if sum(c.isalpha() for c in part) >= 2:
                sentences.append(part)
    return sentences


def split_clauses(sentence: str) -> list[str]:
    return [c.strip(" ,.") for c in _CLAUSE.split(sentence) if c and len(c.strip(" ,.")) > 2]
