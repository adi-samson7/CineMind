"""Explanations assembled only from signals that exist in the profile.

Every sentence is backed by an ``evidence`` record naming the feature or titles
that produced it; if nothing personal applies, the explanation says so.
"""

from __future__ import annotations

import numpy as np

from app.ml.catalog import Catalog
from app.ml.content_based import shared_characteristics, similarity_matrix
from app.ml.hybrid_recommender import Scored
from app.ml.traits import PRESENT, TRAIT_BY_ID
from app.ml.user_profile_builder import UserProfile
from app.providers.metadata_normalizer import (
    CANONICAL_GENRES,
    COUNTRY_NAMES,
    LANGUAGE_NAMES,
)

NEIGHBOUR_THRESHOLD = 0.2


def feature_label(key: str) -> str:
    namespace, _, value = key.partition(":")
    if namespace == "genre":
        return CANONICAL_GENRES.get(value, value)
    if namespace == "trait":
        return TRAIT_BY_ID[value].label if value in TRAIT_BY_ID else value
    if namespace == "lang":
        return LANGUAGE_NAMES.get(value, value)
    if namespace == "country":
        return COUNTRY_NAMES.get(value, value)
    if namespace == "decade":
        return f"{value}s"
    if namespace == "runtime":
        return f"{value} runtime".capitalize()
    if namespace == "series":
        return {"limited": "Limited series", "long_running": "Long-running series",
                "completed": "Completed series", "airing": "Currently airing"}.get(value, value)
    return value.title() if namespace == "kw" else value


def _entry(kind: str, text: str, weight: float, **evidence) -> dict:
    return {"kind": kind, "text": text[:500], "weight": round(float(weight), 3),
            "evidence": evidence}


def _neighbour(catalog, profile, position) -> dict | None:
    liked = [(p, w) for p, w in profile.liked if w >= 0.3 and p != position]
    if not liked:
        return None
    rows = [p for p, _ in liked]
    similarity = similarity_matrix(catalog, [position], rows)[0]
    weighted = similarity * (0.6 + 0.4 * np.array([w for _, w in liked]))
    best = int(np.argmax(weighted))
    if similarity[best] < NEIGHBOUR_THRESHOLD:
        return None
    other = catalog.items[rows[best]]
    interaction = profile.interactions.get(other.id)
    verb = "liked"
    if interaction and (interaction.reaction == "loved" or (interaction.rating or 0) >= 4.5):
        verb = "loved"
    elif interaction and interaction.onboarding == "love" and not interaction.rating:
        verb = "named as a favourite"
    shared = shared_characteristics(catalog, position, rows[best])
    lead = f"You named {other.title} as a favourite" if verb == "named as a favourite" else (
        f"You {verb} {other.title}"
    )
    if shared:
        text = f"{lead}; both share {', '.join(shared)}."
    else:
        text = f"{lead}, and this story is described in a similar way."
    return _entry("similar_title", text, similarity[best] + 0.25, title_id=other.id,
                  shared=shared, similarity=round(float(similarity[best]), 3))


def _feature_explanations(catalog: Catalog, profile: UserProfile, position: int) -> list[dict]:
    item = catalog.items[position]
    keys = list(catalog.space.maps[position])
    keys += [f"trait:{t}" for t, s in catalog.trait_scores(position).items() if s >= PRESENT]
    found = []
    for key in keys:
        stat = profile.features.get(key)
        if stat is None or stat.affinity < 0.18:
            continue
        namespace, _, value = key.partition(":")
        liked = [t for t in dict.fromkeys(stat.liked) if t != item.id and t in catalog.index]
        stated = stat.stated > 0
        if not liked and not stated and not stat.comments:
            continue
        names = [catalog.get(t).title for t in liked[:2]]
        weight = stat.affinity
        if namespace == "trait":
            phrase = TRAIT_BY_ID[value].phrase
            if len(liked) >= 2:
                text = f"You tend to enjoy {phrase}, as in {' and '.join(names)}."
            elif stat.comments:
                text = f"Your comments suggest you value {phrase}."
            elif stated:
                text = f"Matches your stated interest in {phrase}."
            else:
                text = f"Like {names[0]}, it offers {phrase}."
            weight += 0.22
        elif namespace in ("director", "creator", "writer", "cast"):
            if not liked:
                continue
            role = {"director": "Directed by", "creator": "Created by",
                    "writer": "Written by", "cast": "Features"}[namespace]
            text = f"{role} {value}, whose {names[0]} you responded well to."
            weight += {"director": 0.25, "creator": 0.22}.get(namespace, 0.02)
        elif namespace == "genre":
            label = CANONICAL_GENRES.get(value, value).lower()
            if len(liked) >= 3:
                text = f"You often enjoy {label} titles ({len(liked)} so far)."
                weight += 0.08
            elif stated:
                text = f"You chose {label} as a favourite genre."
            else:
                text = f"You responded well to {label} in {names[0]}."
                weight -= 0.05
        elif namespace == "kw":
            if not liked:
                continue
            text = f"Explores {value}, a theme from {names[0]}."
            weight += 0.05
        elif namespace in ("lang", "country"):
            if stated:
                text = f"Matches your preference for {feature_label(key)} " + (
                    "language titles." if namespace == "lang" else "productions.")
            elif len(liked) >= 3:
                text = f"You often enjoy titles from the {feature_label(key)} side of cinema." \
                    if namespace == "country" else \
                    f"You often enjoy {feature_label(key)}-language titles."
            else:
                continue
            weight -= 0.12
        elif namespace in ("decade", "runtime", "series"):
            if not stated:
                continue
            text = f"Fits your preference: {feature_label(key)}."
            weight -= 0.2
        else:
            continue
        found.append(
            _entry(namespace, text, weight, feature=key, title_ids=liked[:5], stated=stated,
                   affinity=round(stat.affinity, 3), comments=stat.comments[:2])
        )
    found.sort(key=lambda e: e["weight"], reverse=True)
    # One explanation per kind keeps the reasons varied.
    unique: dict[str, dict] = {}
    for entry in found:
        unique.setdefault(entry["kind"], entry)
    return list(unique.values())


def _quality_text(catalog: Catalog, position: int) -> str | None:
    item = catalog.items[position]
    if item.vote_average and item.vote_average >= 7:
        votes = f" from {item.vote_count:,} votes" if item.vote_count else ""
        return f"Well rated: {item.vote_average:.1f}/10{votes}."
    if catalog.popularity[position] >= 0.7:
        return "Widely known and covered, which is a useful starting point."
    return None


def explain(
    catalog: Catalog,
    profile: UserProfile,
    scored: Scored,
    position: int,
    *,
    exploration: bool = False,
    limit: int = 3,
) -> list[dict]:
    reasons: list[dict] = []
    if exploration:
        item = catalog.items[position]
        genre = item.genre_names[0].lower() if item.genre_names else "title"
        reasons.append(
            _entry("exploration",
                   f"Exploration pick: a well-regarded {genre} choice outside your usual "
                   "patterns.", 2.0, quality=round(float(catalog.quality[position]), 3))
        )
    neighbour = _neighbour(catalog, profile, position)
    if neighbour:
        reasons.append(neighbour)
    reasons += _feature_explanations(catalog, profile, position)
    collaborative = scored.collaborative
    title_id = catalog.items[position].id
    if collaborative.available and collaborative.scores.get(title_id, 0) >= 0.7:
        sources = [
            catalog.get(t).title for t in collaborative.neighbours.get(title_id, [])
            if t in catalog.index
        ]
        if sources:
            reasons.append(
                _entry("collaborative",
                       f"People who liked {sources[0]} as you did also enjoyed this.",
                       0.45, title_ids=collaborative.neighbours[title_id])
            )
    reasons.sort(key=lambda e: e["weight"], reverse=True)
    reasons = reasons[:limit]
    if not reasons or (exploration and len(reasons) == 1):
        quality = _quality_text(catalog, position)
        if quality:
            reasons.append(_entry("quality", quality, 0.1))
        if not exploration:
            reasons.append(
                _entry("learning",
                       "No strong personal signal yet; rate a few titles to sharpen this.", 0.0)
            )
    return reasons[:limit]
