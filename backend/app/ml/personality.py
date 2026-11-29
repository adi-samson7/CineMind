"""A short taste description composed only from supported profile signals."""

from __future__ import annotations

from app.ml.catalog import Catalog
from app.ml.traits import TRAIT_BY_ID
from app.ml.user_profile_builder import UserProfile, supported_traits, top_features
from app.providers.metadata_normalizer import CANONICAL_GENRES, LANGUAGE_NAMES


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def describe_taste(catalog: Catalog, profile: UserProfile) -> str:
    if not profile.has_evidence:
        return (
            "We do not know your taste yet. Complete onboarding or rate a few titles and "
            "this description will take shape."
        )
    behaviour = len(profile.signals)
    traits = [t for t in supported_traits(catalog, profile) if t["status"] != "rejected"]
    liked = [TRAIT_BY_ID[t["id"]].phrase for t in traits if t["direction"] == "likes"][:3]
    avoided = [TRAIT_BY_ID[t["id"]].phrase for t in traits if t["direction"] == "dislikes"][:2]
    genres = [
        CANONICAL_GENRES.get(g["key"], g["key"]).lower()
        for g in top_features(profile, "genre", limit=3)
    ]
    disliked = [
        CANONICAL_GENRES.get(g["key"], g["key"]).lower()
        for g in top_features(profile, "genre", limit=2, negative=True, min_titles=2)
    ]
    sentences = []
    if liked:
        sentences.append(f"You are drawn to {_join(liked)}.")
    if genres:
        lead = "You are particularly interested in" if liked else "So far you lean towards"
        sentences.append(f"{lead} {_join(genres)}.")
    languages = [
        LANGUAGE_NAMES.get(f["key"], f["key"])
        for f in top_features(profile, "lang", limit=4, min_titles=2)
        if f["key"] != "en"
    ][:2]
    if languages:
        sentences.append(f"{_join(languages)}-language storytelling features in your taste.")
    if avoided or disliked:
        sentences.append(f"You are less keen on {_join(avoided + disliked)}.")
    if behaviour < 5:
        sentences.append(
            f"This is an early picture based mostly on what you told us and {behaviour} "
            f"title{'s' if behaviour != 1 else ''}."
        )
    return " ".join(sentences) or "Your ratings do not yet point in a clear direction."
