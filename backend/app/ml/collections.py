"""Themed collections, ordered by how well they suit the user."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from app.ml.catalog import Catalog
from app.ml.diversity import diversify
from app.ml.hybrid_recommender import Scored
from app.ml.traits import PRESENT, TRAIT_BY_ID
from app.ml.user_profile_builder import UserProfile

MIN_SIZE = 4


@dataclass(frozen=True)
class Theme:
    id: str
    title: str
    description: str
    test: Callable  # (record, has_trait, popularity percentile) -> bool


THEMES: tuple[Theme, ...] = (
    Theme("mind-bending", "Mind-bending movies", "Puzzles of time, memory and reality.",
          lambda i, t, p: i.media_type == "movie" and t("mind_bending", "nonlinear")),
    Theme("intelligent-thrillers", "Intelligent thrillers",
          "Thrillers that run on psychology, twists and hard choices.",
          lambda i, t, p: "thriller" in i.genres
          and t("psychological", "twist", "morally_complex")),
    Theme("dark-psychological", "Dark psychological dramas", "Unsettling studies of the mind.",
          lambda i, t, p: "drama" in i.genres and t("dark") and t("psychological")),
    Theme("underrated-scifi", "Underrated science fiction",
          "Less widely known science fiction.",
          lambda i, t, p: "science-fiction" in i.genres and p < 0.6),
    Theme("mystery-series", "Best mystery series", "Series built around a question.",
          lambda i, t, p: i.media_type == "tv"
          and ("mystery" in i.genres or t("investigation"))),
    Theme("international-crime", "International crime stories",
          "Crime drama beyond the English language.",
          lambda i, t, p: "crime" in i.genres and i.language not in (None, "en")),
    Theme("emotional", "Emotionally powerful stories", "Grief, love and family.",
          lambda i, t, p: t("emotional") and "drama" in i.genres),
    Theme("worlds", "Worlds to get lost in", "Richly built settings.",
          lambda i, t, p: t("worldbuilding")),
    Theme("slow-burn", "Slow-burn and atmospheric", "Patient stories with mood.",
          lambda i, t, p: t("slow_burn", "atmospheric")),
    Theme("grounded", "Drawn from real life", "Realistic and true-story titles.",
          lambda i, t, p: t("grounded")),
    Theme("morally-grey", "Morally grey characters", "No simple heroes.",
          lambda i, t, p: t("morally_complex")),
    Theme("feel-good", "Light and uplifting", "Easy, warm viewing.",
          lambda i, t, p: t("light") and "horror" not in i.genres),
)


def _theme_positions(catalog: Catalog, theme: Theme) -> frozenset[int]:
    """Membership does not depend on the user, so it is worked out once per index."""
    key = f"theme:{theme.id}"
    if key not in catalog.cache:
        found = []
        for position, item in enumerate(catalog.items):
            scores = catalog.trait_scores(position)

            def has(*traits, _scores=scores):
                return any(_scores.get(t, 0) >= PRESENT for t in traits)

            if theme.test(item, has, catalog.popularity[position]):
                found.append(position)
        catalog.cache[key] = frozenset(found)
    return catalog.cache[key]


def members(catalog: Catalog, theme: Theme, candidates: list[int]) -> list[int]:
    matching = _theme_positions(catalog, theme)
    return [p for p in candidates if p in matching]


def build_collections(
    catalog: Catalog,
    profile: UserProfile,
    scored: Scored,
    candidates: list[int],
    *,
    limit: int = 6,
    size: int = 14,
) -> list[dict]:
    built = []
    for theme in THEMES:
        found = members(catalog, theme, candidates)
        if len(found) < MIN_SIZE:
            continue
        top = np.sort(scored.final[found])[::-1][:8]
        picks = diversify(catalog, scored.final, found, size)
        built.append(
            {"id": theme.id, "title": theme.title, "description": theme.description,
             "positions": picks, "affinity": float(top.mean())}
        )
    # Collections around the user's strongest learned traits.
    traits = sorted(
        ((k[6:], v) for k, v in profile.affinity.items() if k.startswith("trait:") and v > 0.3),
        key=lambda kv: kv[1], reverse=True,
    )[:2]
    for trait_id, strength in traits:
        found = [
            p for p in candidates if catalog.trait_scores(p).get(trait_id, 0) >= PRESENT
        ]
        if len(found) < MIN_SIZE:
            continue
        built.append(
            {"id": f"for-you-{trait_id}",
             "title": f"For your love of {TRAIT_BY_ID[trait_id].phrase}",
             "description": "Created from a pattern in your ratings and preferences.",
             "positions": diversify(catalog, scored.final, found, size),
             "affinity": float(np.sort(scored.final[found])[::-1][:8].mean()) + 0.1 * strength}
        )
    built.sort(key=lambda c: c["affinity"], reverse=True)
    return built[:limit]
