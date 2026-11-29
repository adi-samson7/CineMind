"""Sanity check of the recommender on your real catalogue with SYNTHETIC personas.

Nothing is stored: each persona is built in memory from a few titles that exist
in the catalogue, then ranked with the same code the app uses.

    python scripts/persona_demo.py
    python scripts/persona_demo.py --like "Dark" "Stranger Things" --dislike "Friends"
"""

from __future__ import annotations

import argparse

import _common  # noqa: F401

from app.database.base import utcnow
from app.database.session import session_scope
from app.ml.catalog import get_catalog
from app.ml.diversity import diversify
from app.ml.explanations import explain
from app.ml.hybrid_recommender import HybridRecommender
from app.ml.personality import describe_taste
from app.ml.preference_learner import Interaction
from app.ml.query_parser import match_reference
from app.ml.user_profile_builder import ExplicitPreferences, build_profile

PERSONAS = {
    "Crime and moral complexity": (["Breaking Bad", "The Wire", "Ozark"], ["Friends"]),
    "Mystery and science fiction": (["Dark", "Fringe", "Westworld"], ["The Voice"]),
    "Comedy": (["Friends", "The Office", "Parks and Recreation"], ["Hannibal"]),
}


def show(catalog, settings, name: str, likes: list[str], dislikes: list[str]) -> None:
    interactions, found, missing = {}, [], []
    for rating, names in ((5.0, likes), (1.0, dislikes)):
        for title in names:
            position = match_reference(catalog, title)
            if position is None:
                missing.append(title)
                continue
            item = catalog.items[position]
            found.append(f"{item.title} ({rating:g}★)")
            interactions[item.id] = Interaction(item.id, rating=rating,
                                                timestamps={"rating": utcnow()})
    print(f"\n=== {name} (synthetic) ===")
    if not interactions:
        print("  None of these titles are in the catalogue:", ", ".join(missing))
        return
    print("  rated:", ", ".join(found))
    if missing:
        print("  not in catalogue:", ", ".join(missing))
    profile = build_profile(catalog, interactions, ExplicitPreferences(), utcnow())
    scored = HybridRecommender(settings.recommendation_weights).score(catalog, profile)
    candidates = [p for p, i in enumerate(catalog.items) if i.id not in profile.excluded]
    print("  profile:", describe_taste(catalog, profile))
    for position in diversify(catalog, scored.final, candidates, 8):
        item = catalog.items[position]
        reason = explain(catalog, profile, scored, position, limit=1)[0]["text"]
        print(f"  {int(scored.match[position]):3d}%  {item.title[:34]:34} "
              f"{'/'.join(item.genres[:3])[:30]:30} {reason[:110]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--like", nargs="*", default=[])
    parser.add_argument("--dislike", nargs="*", default=[])
    args = parser.parse_args()
    with session_scope() as db:
        catalog = get_catalog(db)
    if not len(catalog):
        print("The catalogue is empty. Run scripts/import_metadata.py first.")
        return
    settings = _common.settings
    if args.like or args.dislike:
        show(catalog, settings, "Your selection", args.like, args.dislike)
        return
    for name, (likes, dislikes) in PERSONAS.items():
        show(catalog, settings, name, likes, dislikes)


if __name__ == "__main__":
    main()
