"""Builds a user's taste profile from signals and explicit preferences.

Feature affinity is a shrunk preference ratio in [-1, 1]::

    affinity = (positive - negative) / (positive + negative + prior)

so one piece of evidence moves a preference only a little. Negative evidence
about broad features (genre, language, ...) from a single title is further
dampened, which stops one bad film from condemning a whole genre.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np

from app.ml.catalog import Catalog
from app.ml.preference_learner import Interaction, Signal, comment_hints, title_signal
from app.ml.traits import PRESENT, TRAIT_BY_ID, TRAIT_IDS

PRIOR_STRENGTH = 2.0
BROAD = ("genre", "lang", "country", "decade", "runtime", "series", "cert", "trait")
# Style question -> (trait for a positive answer, trait for a negative answer)
STYLE_TRAITS: dict[str, tuple[str | None, str | None]] = {
    "slow_burn": ("slow_burn", "fast_paced"),
    "character_driven": ("character_driven", "fast_paced"),
    "ambiguous_endings": ("ambiguous_ending", None),
    "dark": ("dark", "light"),
    "imaginative": ("imaginative", "grounded"),
    "experimental": ("experimental", None),
}
ERA_DECADES = {
    "classic": [1920, 1930, 1940, 1950], "1960s": [1960], "1970s": [1970], "1980s": [1980],
    "1990s": [1990], "2000s": [2000], "2010s": [2010], "2020s": [2020],
}


@dataclass
class ExplicitPreferences:
    genres: dict[str, float] = field(default_factory=dict)
    languages: dict[str, float] = field(default_factory=dict)
    countries: dict[str, float] = field(default_factory=dict)
    eras: list[str] = field(default_factory=list)
    content_type: str = "both"
    runtimes: list[str] = field(default_factory=list)
    series: list[str] = field(default_factory=list)
    style: dict[str, float] = field(default_factory=dict)
    trait_overrides: dict[str, str] = field(default_factory=dict)
    description: str = ""

    def priors(self) -> dict[str, float]:
        """Pseudo-evidence per feature stated by the user (positive or negative)."""
        priors: dict[str, float] = {}
        for genre, weight in self.genres.items():
            priors[f"genre:{genre}"] = 1.6 * weight
        for code, weight in self.languages.items():
            priors[f"lang:{code}"] = 1.5 * weight
        for code, weight in self.countries.items():
            priors[f"country:{code}"] = 1.2 * weight
        for era in self.eras:
            for decade in ERA_DECADES.get(era, []):
                priors[f"decade:{decade}"] = 0.9
        for runtime in self.runtimes:
            priors[f"runtime:{runtime}"] = 0.9
        for kind in self.series:
            priors[f"series:{kind}"] = 0.9
        for question, answer in self.style.items():
            positive, negative = STYLE_TRAITS.get(question, (None, None))
            if answer > 0 and positive:
                priors[f"trait:{positive}"] = priors.get(f"trait:{positive}", 0) + 1.5 * answer
            elif answer < 0:
                if positive:
                    priors[f"trait:{positive}"] = priors.get(f"trait:{positive}", 0) + 1.2 * answer
                if negative:
                    priors[f"trait:{negative}"] = priors.get(f"trait:{negative}", 0) - 1.0 * answer
        return priors

    @property
    def count(self) -> int:
        return (len(self.priors()) + bool(self.description.strip())
                + bool(self.style.get("mainstream")))

    def describe(self) -> str:
        """Natural-language statement of preferences, used as a semantic query."""
        parts = [self.description.strip()]
        genres = [g.replace("-", " ") for g, w in self.genres.items() if w > 0]
        if genres:
            parts.append("I enjoy " + ", ".join(genres) + " stories.")
        for key, value in self.priors().items():
            if key.startswith("trait:") and value > 0:
                parts.append(TRAIT_BY_ID[key[6:]].prototype)
        return " ".join(p for p in parts if p)


@dataclass
class FeatureStat:
    positive: float = 0.0
    negative: float = 0.0
    stated: float = 0.0  # explicit prior, signed
    liked: list[int] = field(default_factory=list)
    disliked: list[int] = field(default_factory=list)
    comments: list[str] = field(default_factory=list)

    @property
    def affinity(self) -> float:
        positive = self.positive + max(self.stated, 0)
        negative = self.negative + max(-self.stated, 0)
        total = positive + negative
        return (positive - negative) / (total + PRIOR_STRENGTH) if total else 0.0

    @property
    def evidence(self) -> int:
        return len(set(self.liked) | set(self.disliked))


@dataclass
class UserProfile:
    signals: dict[int, Signal]
    features: dict[str, FeatureStat]
    affinity: dict[str, float]
    positive_vector: np.ndarray
    negative_vector: np.ndarray
    liked: list[tuple[int, float]]  # (catalogue position, weight)
    disliked: list[tuple[int, float]]
    query_vector: np.ndarray | None
    excluded: set[int]
    explicit: ExplicitPreferences
    interactions: dict[int, Interaction]

    @property
    def signal_count(self) -> int:
        return len(self.signals)

    @property
    def maturity(self) -> float:
        """0 for a blank profile, approaching 1 as evidence accumulates."""
        effective = sum(s.evidence for s in self.signals.values())
        effective += min(self.explicit.count, 8) * 0.35
        return effective / (effective + 4)

    @property
    def has_evidence(self) -> bool:
        return bool(self.signals) or self.explicit.count > 0


def build_profile(
    catalog: Catalog,
    interactions: dict[int, Interaction],
    explicit: ExplicitPreferences,
    now: datetime,
    half_life_days: float = 180.0,
) -> UserProfile:
    signals: dict[int, Signal] = {}
    stats: dict[str, FeatureStat] = defaultdict(FeatureStat)
    excluded: set[int] = set()
    for title_id, interaction in interactions.items():
        if (
            interaction.rating is not None or interaction.reaction or interaction.onboarding
            or interaction.interest or interaction.status or interaction.watch_count
            or interaction.favorite or interaction.watchlist or interaction.steer
        ):
            excluded.add(title_id)
        signal = title_signal(interaction, now, half_life_days)
        if signal and title_id in catalog.index:
            signals[title_id] = signal

    liked: list[tuple[int, float]] = []
    disliked: list[tuple[int, float]] = []
    comment_targets: dict[tuple[str, float], list[tuple[int, str]]] = defaultdict(list)

    for title_id, signal in signals.items():
        position = catalog.index[title_id]
        weight = signal.weight
        if weight > 0.08:
            liked.append((position, weight))
        elif weight < -0.08:
            disliked.append((position, -weight))
        interaction = interactions[title_id]
        features = dict(catalog.space.maps[position])
        for trait_id, score in catalog.trait_scores(position).items():
            if score >= PRESENT:
                features[f"trait:{trait_id}"] = score
        focus = set(interaction.steer_focus) if interaction.steer else set()
        for key, strength in features.items():
            share = strength
            if focus:
                # The user said which characteristics drove the steer.
                share = strength * (1.8 if key in focus else 0.35)
            stat = stats[key]
            if weight > 0:
                stat.positive += weight * share
                if weight > 0.08:
                    stat.liked.append(title_id)
            elif weight < 0:
                stat.negative += -weight * share
                if weight < -0.08:
                    stat.disliked.append(title_id)

    for title_id, interaction in interactions.items():
        for text in [*interaction.comments, interaction.review]:
            for feature, direction, phrase in comment_hints(text):
                comment_targets[(feature, direction)].append((title_id, phrase))

    # A single comment has a third of the force of three agreeing ones.
    for (feature, direction), mentions in comment_targets.items():
        titles = {t for t, _ in mentions}
        strength = 1.8 * min(1.0, len(titles) / 3) * (len(titles) / (len(titles) + 1))
        stat = stats[feature]
        if direction > 0:
            stat.positive += strength
            stat.liked += list(titles)
        else:
            stat.negative += strength
            stat.disliked += list(titles)
        stat.comments += [phrase for _, phrase in mentions][:3]

    for key, value in explicit.priors().items():
        stats[key].stated += value

    # Dampen broad dislikes that rest on a single title.
    for key, stat in stats.items():
        if key.split(":", 1)[0] in BROAD and len(set(stat.disliked)) == 1 and not stat.comments:
            stat.negative *= 0.5

    for trait_id, verdict in explicit.trait_overrides.items():
        key = f"trait:{trait_id}"
        if trait_id in TRAIT_IDS:
            if verdict == "rejected":
                stats[key] = FeatureStat()
            elif verdict == "confirmed":
                stats[key].stated = max(stats[key].stated, 0) + 3.0

    affinity = {key: stat.affinity for key, stat in stats.items() if stat.affinity}

    # Taste vectors: titles the user reacted to, plus features they stated.
    positions = [p for p, _ in liked]
    positive = catalog.space.weighted_vector(positions, [w for _, w in liked])
    stated = np.zeros_like(positive)
    column = {name: i for i, name in enumerate(catalog.space.names)}
    for key, value in explicit.priors().items():
        if value > 0 and key in column:
            stated[column[key]] = value
    if stated.any():
        stated /= np.linalg.norm(stated)
        share = 1 / (1 + 0.5 * len(liked))  # behaviour gradually outweighs statements
        positive = (1 - share) * positive + share * stated
        positive /= np.linalg.norm(positive) or 1.0
    negative = catalog.space.weighted_vector(
        [p for p, _ in disliked], [w for _, w in disliked]
    )

    query_parts: list[tuple[str, float]] = []
    if explicit.describe():
        query_parts.append((explicit.describe(), 1.0))
    reviews = [
        (i.review, signals[t].weight) for t, i in interactions.items()
        if i.review and t in signals and signals[t].weight > 0.3
    ]
    query_parts += sorted(reviews, key=lambda r: r[1], reverse=True)[:5]
    query_vector = None
    if query_parts and len(catalog):
        encoded = catalog.embedder.encode([text for text, _ in query_parts])
        weights = np.array([w for _, w in query_parts], dtype=np.float32)
        query_vector = (weights[:, None] * encoded).sum(axis=0)
        norm = np.linalg.norm(query_vector)
        query_vector = query_vector / norm if norm else None

    return UserProfile(
        signals=signals, features=dict(stats), affinity=affinity, positive_vector=positive,
        negative_vector=negative, liked=liked, disliked=disliked, query_vector=query_vector,
        excluded=excluded, explicit=explicit, interactions=interactions,
    )


# --- human-readable views ----------------------------------------------------

TRAIT_MIN_TITLES = 3


def supported_traits(catalog: Catalog, profile: UserProfile) -> list[dict]:
    """Nuanced patterns backed by enough evidence (or stated by the user)."""
    out = []
    liked_positions = [p for p, _ in profile.liked]
    for index, trait_id in enumerate(TRAIT_IDS):
        stat = profile.features.get(f"trait:{trait_id}")
        override = profile.explicit.trait_overrides.get(trait_id)
        if override == "rejected":
            out.append({"id": trait_id, "label": TRAIT_BY_ID[trait_id].label,
                        "status": "rejected", "direction": "none", "strength": 0.0,
                        "liked_title_ids": [], "disliked_title_ids": [], "basis": []})
            continue
        if stat is None:
            continue
        base = float((catalog.traits[:, index] >= PRESENT).mean()) if len(catalog) else 0.0
        share = (
            float((catalog.traits[liked_positions, index] >= PRESENT).mean())
            if liked_positions else 0.0
        )
        affinity = stat.affinity
        liked_titles = list(dict.fromkeys(stat.liked))
        disliked_titles = list(dict.fromkeys(stat.disliked))
        basis = []
        positive = (
            affinity > 0.25 and len(liked_titles) >= TRAIT_MIN_TITLES
            and (share >= base * 1.15 or stat.comments)
        )
        negative = affinity < -0.25 and len(disliked_titles) >= 2
        if override == "confirmed":
            positive, negative = True, False
            basis.append("confirmed by you")
        elif stat.stated:
            basis.append("from your stated preferences")
            positive = positive or affinity > 0.3
            negative = negative or affinity < -0.3
        if not (positive or negative):
            continue
        if positive and liked_titles:
            basis.append(
                f"{len(liked_titles)} titles you responded well to "
                f"({share:.0%} of your likes vs {base:.0%} of the catalogue)"
            )
        if negative and disliked_titles:
            basis.append(f"{len(disliked_titles)} titles you responded badly to")
        if stat.comments:
            basis.append("your comments: " + ", ".join(f"“{c}”" for c in stat.comments[:2]))
        out.append(
            {
                "id": trait_id, "label": TRAIT_BY_ID[trait_id].label,
                "status": "confirmed" if override == "confirmed" else "inferred",
                "direction": "likes" if positive else "dislikes",
                "strength": round(abs(affinity), 3),
                "liked_title_ids": liked_titles[:6], "disliked_title_ids": disliked_titles[:6],
                "basis": basis,
            }
        )
    out.sort(key=lambda t: (t["status"] == "rejected", -t["strength"]))
    return out


def top_features(
    profile: UserProfile, namespace: str, *, limit: int = 8, negative: bool = False,
    min_titles: int = 1,
) -> list[dict]:
    prefix = namespace + ":"
    rows = []
    for key, stat in profile.features.items():
        affinity = stat.affinity
        if not key.startswith(prefix) or (affinity >= 0 if negative else affinity <= 0):
            continue
        titles = len(set(stat.disliked if negative else stat.liked))
        if titles < min_titles and not stat.stated:
            continue
        rows.append(
            {"key": key[len(prefix):], "affinity": round(affinity, 3), "titles": titles,
             "stated": bool(stat.stated)}
        )
    rows.sort(key=lambda r: (abs(r["affinity"]), r["titles"]), reverse=True)
    return rows[:limit]
