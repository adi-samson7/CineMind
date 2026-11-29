from datetime import timedelta

import numpy as np
import pytest

from app.database.base import utcnow
from app.ml.collaborative import CollaborativeModel
from app.ml.content_based import content_scores, similar_titles
from app.ml.diversity import diversify, exploration_candidates, recommend_list
from app.ml.embeddings import LSAEmbedder
from app.ml.evaluation import (
    evaluate,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    time_split,
)
from app.ml.explanations import explain
from app.ml.hybrid_recommender import HybridRecommender, fit_calibration, match_from_score
from app.ml.preference_learner import (
    Interaction,
    comment_hints,
    recency_factor,
    title_signal,
)
from app.ml.traits import PRESENT, TRAIT_IDS, score_traits
from app.ml.user_profile_builder import ExplicitPreferences, build_profile, supported_traits

WEIGHTS = {"content": .35, "profile": .25, "semantic": .2, "collaborative": .1, "quality": .1}
NOW = utcnow()


def act(catalog, ids, **kinds) -> dict[int, Interaction]:
    """act(catalog, ids, rating=[...]) style helper: one interaction per name."""
    out = {}
    for name, fields in kinds.items():
        title_id = ids[name.replace("_", " ")]
        out[title_id] = Interaction(title_id, timestamps={"rating": NOW}, **fields)
    return out


def interactions(titles, spec: dict[str, dict]) -> dict[int, Interaction]:
    return {
        titles[name]: Interaction(titles[name], timestamps={"rating": NOW}, **fields)
        for name, fields in spec.items()
    }


def profile_for(catalog, titles, spec=None, **explicit):
    return build_profile(
        catalog, interactions(titles, spec or {}), ExplicitPreferences(**explicit), NOW)


def position(catalog, titles, name) -> int:
    return catalog.index[titles[name]]


# -- signals ----------------------------------------------------------------------


@pytest.mark.parametrize("fields, low, high", [
    ({"rating": 5.0}, 0.99, 1.01), ({"rating": 4.0}, 0.55, 0.65),
    ({"rating": 3.0}, 0.0, 0.1), ({"rating": 2.0}, -0.65, -0.55),
    ({"rating": 1.0}, -1.01, -0.99), ({"reaction": "disliked"}, -1.0, -0.8),
    ({"watchlist": True}, 0.2, 0.3), ({"status": "watched"}, 0.05, 0.15),
    ({"status": "dropped"}, -0.5, -0.4), ({"interest": "hidden"}, -0.4, -0.3),
    ({"status": "watched", "watch_count": 3}, 0.8, 1.0),
    ({"onboarding": "love"}, 0.75, 0.85),
])
def test_signal_strengths(fields, low, high):
    assert low <= title_signal(Interaction(1, **fields), NOW).value <= high


def test_explicit_opinion_outranks_behaviour():
    watched_but_disliked = Interaction(
        1, rating=1.0, status="completed", watch_count=2, favorite=False)
    assert title_signal(watched_but_disliked, NOW).value <= -0.99
    assert title_signal(Interaction(1, rating=5.0), NOW).value > title_signal(
        Interaction(1, status="completed"), NOW).value
    assert title_signal(Interaction(1), NOW) is None


def test_recency_decays_to_a_floor():
    assert recency_factor(0, 180) == 1
    assert recency_factor(180, 180) == pytest.approx(0.675)
    assert recency_factor(100000, 180) == pytest.approx(0.35)
    old = Interaction(1, rating=5.0, timestamps={"rating": NOW - timedelta(days=720)})
    new = Interaction(2, rating=5.0, timestamps={"rating": NOW})
    assert 0.35 < title_signal(old, NOW).weight < title_signal(new, NOW).weight


def test_comment_hints():
    assert comment_hints("I disliked this because the story was too slow.")[0][:2] == (
        "trait:slow_burn", -1.0)
    assert comment_hints("The twist was predictable")[0][:2] == ("trait:twist", 1.0)
    assert comment_hints("unnecessary romance")[0][0] == "trait:romance_focus"
    assert comment_hints("It was not too slow at all") == []
    assert comment_hints("Fine.") == []


# -- features, traits, embeddings -----------------------------------------------------


def test_similarity_groups_related_titles(catalog, titles):
    names = [catalog.items[p].title for p, _ in similar_titles(catalog, titles["Star Breaker"], 4)]
    action = {"Titan Strike", "Nova Assault", "Orbital Fury"}
    assert names[0] in action and len(set(names) & action) >= 2
    assert not set(names) & {"Sunday at Marigold", "River Teacher", "The Mill Strike"}
    row = catalog.space.matrix[position(catalog, titles, "Star Breaker")]
    assert float((row @ row.T).toarray()[0, 0]) == pytest.approx(1.0)


def test_trait_extraction_needs_textual_evidence(catalog, titles):
    def traits(name):
        return catalog.trait_scores(position(catalog, titles, name))

    assert traits("Fourth Recursion")["mind_bending"] >= PRESENT
    assert traits("Signal of Thought")["philosophical"] >= PRESENT
    assert traits("Titan Strike")["spectacle"] >= PRESENT
    assert traits("Titan Strike").get("philosophical", 0) < PRESENT
    record = catalog.items[position(catalog, titles, "Laugh Track Lane")]
    record_scores, evidence = score_traits(record)
    assert all(evidence.get(t) for t, s in record_scores.items() if s >= PRESENT)


def test_genre_alone_never_establishes_a_trait(catalog):
    from app.ml.features import TitleRecord

    bare = TitleRecord(id=1, media_type="movie", title="x",
                       genres=["romance", "drama", "action", "documentary", "fantasy"])
    scores, _ = score_traits(bare)
    assert scores and max(scores.values()) < PRESENT


def test_lsa_embeddings_are_normalised_and_meaningful():
    corpus = ["space alien invasion battle", "romantic wedding love story",
              "detective murder investigation", "alien space ship fight",
              "love and marriage romance", "police detective solves crime"] * 2
    model = LSAEmbedder(corpus)
    vectors = model.encode(["alien space battle", "space alien fight", "wedding romance love"])
    assert np.allclose(np.linalg.norm(vectors, axis=1), 1, atol=1e-5)
    assert vectors[0] @ vectors[1] > vectors[0] @ vectors[2]


def test_embeddings_persist_and_update_only_when_text_changes(db, titles):
    from app.ml.catalog import get_catalog
    from app.models.metadata import Title
    from app.models.ml import TitleEmbedding

    get_catalog(db, force=True)
    before = {r.title_id: r.created_at for r in db.query(TitleEmbedding)}
    assert len(before) == len(titles)
    changed = db.get(Title, titles["Glass Hour"])
    changed.overview = "A completely different synopsis about a lighthouse."
    db.commit()
    get_catalog(db, force=True)
    db.expire_all()
    after = {r.title_id: r.created_at for r in db.query(TitleEmbedding)}
    assert [t for t in after if after[t] != before[t]] == [changed.id]


# -- profile and scoring ------------------------------------------------------------


def test_cold_start_uses_onboarding(catalog, titles):
    blank = profile_for(catalog, titles)
    scored = HybridRecommender(WEIGHTS).score(catalog, blank)
    assert scored.match is None and not blank.has_evidence
    assert np.allclose(scored.final, catalog.quality)

    stated = profile_for(catalog, titles, genres={"horror": 1}, languages={"ko": 1})
    scored = HybridRecommender(WEIGHTS).score(catalog, stated)
    top = [catalog.items[p] for p in np.argsort(-scored.final)[:8]]
    assert sum("horror" in i.genres or i.language == "ko" for i in top) >= 5
    assert scored.match is not None


def test_quality_weight_shrinks_as_profile_matures():
    recommender = HybridRecommender(WEIGHTS)
    young, mature = recommender.effective_weights(0.0), recommender.effective_weights(1.0)
    assert young["quality"] > mature["quality"] == pytest.approx(0.1)
    assert young["content"] < mature["content"] == pytest.approx(0.35)
    assert young["quality"] < young["content"] + young["profile"] + young["semantic"]


def test_unavailable_components_are_redistributed(catalog, titles):
    profile = profile_for(catalog, titles, {"Paper Memory": {"rating": 5.0}})
    scored = HybridRecommender(WEIGHTS).score(catalog, profile)
    assert scored.weights["collaborative"] == 0
    assert sum(scored.weights.values()) == pytest.approx(1, abs=0.01)
    assert "collaborative" not in scored.breakdown(0)


def test_negative_preferences_lower_similar_titles(catalog, titles):
    liked = {"Signal of Thought": {"rating": 5.0}}
    recommender = HybridRecommender(WEIGHTS)
    base = recommender.score(catalog, profile_for(catalog, titles, liked)).final
    rejected = recommender.score(catalog, profile_for(
        catalog, titles, liked | {"Star Breaker": {"reaction": "disliked"}})).final
    for name in ("Titan Strike", "Nova Assault", "Orbital Fury"):
        p = position(catalog, titles, name)
        assert rejected[p] < base[p]
    mean_drop = np.mean([base[position(catalog, titles, n)] - rejected[position(catalog, titles, n)]
                         for n in ("Titan Strike", "Nova Assault")])
    other = position(catalog, titles, "The Quiet Equation")
    assert base[other] - rejected[other] < mean_drop


def test_single_dislike_does_not_condemn_a_genre(catalog, titles):
    one = profile_for(catalog, titles, {"Skinless Night": {"reaction": "disliked"}})
    two = profile_for(catalog, titles, {"Skinless Night": {"reaction": "disliked"},
                                        "The Cellar Choir": {"reaction": "disliked"}})
    assert -0.2 < one.affinity["genre:horror"] < 0
    assert two.affinity["genre:horror"] < 2 * one.affinity["genre:horror"]


def test_one_comment_is_weak_and_repeated_comments_are_strong(catalog, titles):
    def affinity(names):
        profile = profile_for(catalog, titles, {
            n: {"comments": ["This was way too slow."], "interest": "hidden"} for n in names})
        return profile.features["trait:slow_burn"].affinity

    one = affinity(["River Teacher"])
    three = affinity(["River Teacher", "Sunday at Marigold", "Laugh Track Lane"])
    assert -0.3 < one < 0 and three < 2 * one


def test_four_science_fiction_fans_diverge(catalog, titles):
    """The specification's central example: same genre, different reasons."""
    groups = {
        "spectacle": ["Star Breaker", "Titan Strike"],
        "philosophy": ["Signal of Thought", "The Quiet Equation"],
        "emotion": ["Letters Across Light", "The Last Lullaby Station"],
        "worlds": ["The Glass Empire", "Crown of Salt"],
    }
    expected = {"spectacle": {"Nova Assault", "Orbital Fury", "Frontier Reach"},
                "philosophy": {"Mortal Archive", "Echoes of Being"}}
    rankings = {}
    for fan, loved in groups.items():
        profile = profile_for(catalog, titles, {n: {"rating": 5.0} for n in loved},
                              genres={"science-fiction": 1})
        scored = HybridRecommender(WEIGHTS).score(catalog, profile)
        unseen = [p for p, i in enumerate(catalog.items)
                  if "science-fiction" in i.genres and i.id not in profile.excluded]
        rankings[fan] = [catalog.items[p].title
                         for p in sorted(unseen, key=lambda p: -scored.final[p])]
    for fan, wanted in expected.items():
        assert set(rankings[fan][:3]) & wanted, (fan, rankings[fan][:5])
    assert rankings["spectacle"][0] != rankings["philosophy"][0]
    p, s = rankings["philosophy"], rankings["spectacle"]
    assert p.index("Mortal Archive") < s.index("Mortal Archive")
    assert s.index("Nova Assault") < p.index("Nova Assault")


def test_supported_traits_require_evidence_and_respect_corrections(catalog, titles):
    one = profile_for(catalog, titles, {"Fourth Recursion": {"rating": 5.0}})
    assert supported_traits(catalog, one) == []
    spec = {n: {"rating": 5.0}
            for n in ("Fourth Recursion", "Paper Memory", "Nine Lanterns", "Letters Across Light")}
    found = {t["id"]: t for t in supported_traits(catalog, profile_for(catalog, titles, spec))}
    assert found["mind_bending"]["direction"] == "likes"
    assert len(found["mind_bending"]["liked_title_ids"]) >= 3
    corrected = profile_for(catalog, titles, spec,
                            trait_overrides={"mind_bending": "rejected"})
    assert "trait:mind_bending" not in corrected.affinity
    entry = next(t for t in supported_traits(catalog, corrected) if t["id"] == "mind_bending")
    assert entry["status"] == "rejected"
    assert set(found) <= set(TRAIT_IDS)


def test_steering_focus_targets_chosen_characteristics(catalog, titles):
    def build(focus):
        return profile_for(catalog, titles, {
            "Night Ledger": {"steer": "less_like_this", "steer_focus": focus}})

    plain, focused = build([]), build(["lang:ko"])
    assert focused.features["lang:ko"].negative > plain.features["lang:ko"].negative
    assert focused.features["genre:crime"].negative < plain.features["genre:crime"].negative


# -- collaborative --------------------------------------------------------------------


def neighbours_data():
    cluster_a, cluster_b = range(1, 11), range(101, 111)
    data = {}
    for user in range(5):
        data[user] = {i: 1.0 for i in cluster_a if (i + user) % 4}
        data[100 + user] = {i: 1.0 for i in cluster_b if (i + user) % 4}
    data[999] = {1: 1.0, 2: 1.0, 3: 1.0, 5: 1.0, 6: 1.0, 101: -1.0}
    return data


def test_collaborative_prefers_what_similar_users_like():
    result = CollaborativeModel(neighbours_data(), min_users=5).predict(999)
    assert result.available
    a = [v for k, v in result.scores.items() if k < 100]
    b = [v for k, v in result.scores.items() if k > 100]
    assert min(a) > max(b)
    assert not set(result.scores) & {1, 2, 3, 5, 6, 101}
    assert all(set(v) <= {1, 2, 3, 5, 6} for k, v in result.neighbours.items() if k < 100)


def test_collaborative_waits_for_enough_users():
    model = CollaborativeModel({1: {i: 1.0 for i in range(8)}}, min_users=5)
    result = model.predict(1)
    assert not result.available and "Needs 5 users" in result.reason


# -- diversity, exploration, explanations ---------------------------------------------


def test_diversity_limits_repetition(catalog, titles):
    profile = profile_for(catalog, titles, {"Star Breaker": {"rating": 5.0}})
    scores = HybridRecommender(WEIGHTS).score(catalog, profile).final
    candidates = list(range(len(catalog)))
    plain = sorted(candidates, key=lambda p: -scores[p])[:8]
    diverse = diversify(catalog, scores, candidates, 8, relevance_weight=0.5)

    from app.ml.evaluation import intra_list_diversity

    assert intra_list_diversity(catalog, diverse) > intra_list_diversity(catalog, plain)
    directors = [d for p in diverse for d in catalog.items[p].directors]
    assert max(directors.count(d) for d in directors) <= 2
    assert diverse[0] == plain[0] and len(set(diverse)) == 8


def test_exploration_picks_are_flagged_and_avoid_dislikes(catalog, titles):
    profile = profile_for(catalog, titles, {
        "Star Breaker": {"rating": 5.0}, "Titan Strike": {"rating": 5.0},
        "Skinless Night": {"rating": 1.0}, "The Cellar Choir": {"rating": 1.0}})
    scored = HybridRecommender(WEIGHTS).score(catalog, profile)
    candidates = [p for p, i in enumerate(catalog.items) if i.id not in profile.excluded]
    pool = exploration_candidates(catalog, profile, scored, candidates)
    assert pool and all("horror" not in catalog.items[p].genres for p in pool)
    picks = recommend_list(catalog, profile, scored, candidates, 10, 0.2)
    flagged = [p for p, explore in picks if explore]
    assert 1 <= len(flagged) <= 2 and set(flagged) <= set(pool) and len(picks) == 10
    reasons = explain(catalog, profile, scored, flagged[0], exploration=True)
    assert reasons[0]["kind"] == "exploration"


def test_explanations_cite_real_evidence(catalog, titles):
    profile = profile_for(catalog, titles, {"Cold Harbor Debt": {"rating": 5.0}})
    scored = HybridRecommender(WEIGHTS).score(catalog, profile)
    reasons = explain(catalog, profile, scored, position(catalog, titles, "Night Ledger"))
    text = " ".join(r["text"] for r in reasons)
    assert "Cold Harbor Debt" in text and "Park Do-yun" in text
    unrelated = explain(
        catalog, profile, scored, position(catalog, titles, "Sunday at Marigold"))
    for reason in unrelated:
        feature = reason["evidence"].get("feature")
        if feature:
            assert feature in catalog.space.maps[position(catalog, titles, "Sunday at Marigold")]
            assert profile.features[feature].affinity > 0


def test_blank_profile_explanations_admit_it(catalog, titles):
    profile = profile_for(catalog, titles)
    scored = HybridRecommender(WEIGHTS).score(catalog, profile)
    kinds = {r["kind"] for r in explain(catalog, profile, scored, 0)}
    assert "learning" in kinds and kinds <= {"learning", "quality"}


# -- evaluation and calibration ------------------------------------------------------


def test_ranking_metrics():
    ranked, relevant = [1, 2, 3, 4], {2, 4, 9}
    assert precision_at_k(ranked, relevant, 4) == 0.5
    assert recall_at_k(ranked, relevant, 4) == pytest.approx(2 / 3)
    assert 0 < ndcg_at_k(ranked, relevant, 4) < 1
    assert ndcg_at_k([2, 4, 9], relevant, 3) == pytest.approx(1)


def history(titles, names):
    return {
        titles[n]: Interaction(titles[n], rating=5.0,
                               timestamps={"rating": NOW - timedelta(days=100 - i)})
        for i, n in enumerate(names)
    }


def test_time_split_never_trains_on_the_future(titles):
    names = ["Star Breaker", "Titan Strike", "Nova Assault", "Orbital Fury", "Paper Memory",
             "Glass Hour", "Night Ledger", "Crown of Salt", "Mind Ward", "Mortal Archive"]
    train, test, cutoff = time_split(history(titles, names))
    assert not set(train) & set(test)
    assert max(i.latest for i in train.values()) < cutoff <= min(i.latest for i in test.values())


def test_offline_evaluation(catalog, titles):
    names = ["Signal of Thought", "The Quiet Equation", "Letters Across Light",
             "The Last Lullaby Station", "Fourth Recursion", "Paper Memory",
             "The Glass Empire", "Nine Lanterns", "Mortal Archive", "Echoes of Being"]
    users = {1: (history(titles, names), ExplicitPreferences())}
    report = evaluate(catalog, users, WEIGHTS, k=8)
    assert report["status"] == "ok" and report["eligible_users"] == 1
    assert set(report["systems"]) == {"popularity", "content_only", "hybrid"}
    assert report["systems"]["hybrid"]["recall"] >= report["systems"]["popularity"]["recall"]
    assert evaluate(catalog, {}, WEIGHTS)["status"] == "insufficient_data"


def test_calibration_needs_data_and_is_monotonic():
    assert fit_calibration([(0.5, True)] * 10) is None
    rng = np.random.default_rng(1)
    samples = [(float(s), bool(rng.random() < s)) for s in rng.random(400)]
    slope, midpoint = fit_calibration(samples)
    assert slope > 0 and 0.3 < midpoint < 0.7
    values = match_from_score([0.1, 0.5, 0.9], (slope, midpoint))
    assert values[0] < values[1] < values[2] and values.min() >= 1 and values.max() <= 99


def test_content_scores_none_without_evidence(catalog, titles):
    assert content_scores(catalog, profile_for(catalog, titles)) is None
