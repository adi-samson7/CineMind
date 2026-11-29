"""Pipeline tests use a stub classifier; ``-m ml`` also checks the real model."""

import numpy as np
import pytest

from app.ml.sentiment.aggregate import aggregate, recurring_themes
from app.ml.sentiment.analyzer import analyze_many, combine
from app.ml.sentiment.aspects import find_aspects
from app.ml.sentiment.classifier import map_labels, set_classifier
from app.ml.sentiment.datasets import load_aspect_validation
from app.ml.sentiment.evaluate import evaluate_aspects, evaluate_classifier
from app.ml.sentiment.preprocess import (
    clean_review,
    content_hash,
    detect_language,
    split_clauses,
    split_sentences,
)
from app.providers.metadata_normalizer import NormalizedReview
from app.services.review_ingestion import ingest_reviews
from app.tests.conftest import StubSentiment, make_client, ok, register

GOOD = ("The story is gripping and the acting is superb. The cinematography is gorgeous "
        "and I loved every minute of it.")
BAD = ("The pacing drags and the writing is lazy. The ending is a rushed mess and the "
       "film is terribly boring.")
MIXED = ("The acting is superb and the music is wonderful. However the pacing drags and "
         "the ending is a disappointing mess.")


def test_cleaning_and_hashing():
    raw = "**Great** film!!!!!! <br> See [my page](http://x.example) http://spam.example"
    cleaned = clean_review(raw)
    assert cleaned == "Great film!!! See my page"
    assert content_hash("Great film!") == content_hash("great  FILM")
    assert split_sentences("One good line. And another one here.") == [
        "One good line.", "And another one here."]
    assert split_clauses("Acting was good but pacing was bad") == [
        "Acting was good", "pacing was bad"]


def test_language_detection():
    assert detect_language("This is a thoroughly enjoyable film with a lovely story.")[0] == "en"
    assert detect_language("यह फिल्म बहुत अच्छी थी और मुझे पसंद आई।")[0] == "hi"
    assert detect_language("12345 !!!") == ("und", 0.0)


def test_aspects_only_when_discussed():
    assert find_aspects("We saw it on Tuesday.") == []
    assert set(find_aspects("The score and the CGI impressed")) == {"music", "visual_effects"}


def test_label_mapping_to_five_classes():
    five = map_labels(np.array([[0.1, 0.1, 0.1, 0.1, 0.6]]),
                      ["Very Negative", "Negative", "Neutral", "Positive", "Very Positive"])
    assert five.argmax() == 4
    stars = map_labels(np.array([[0.7, 0.1, 0.1, 0.05, 0.05]]),
                       ["1 star", "2 stars", "3 stars", "4 stars", "5 stars"])
    assert stars.argmax() == 0
    three = map_labels(np.array([[0.02, 0.03, 0.95], [0.1, 0.8, 0.1]]),
                       ["negative", "neutral", "positive"])
    assert three[0].argmax() == 4 and three[1].argmax() == 2
    assert np.allclose(three.sum(axis=1), 1)


def test_conflicting_sentences_are_mixed():
    probabilities = np.zeros((2, 5))
    probabilities[0, 4] = probabilities[1, 0] = 1
    assert combine(probabilities, [80, 80])[0] == "mixed"


def test_review_and_aspect_analysis():
    good, bad, mixed = analyze_many([GOOD, BAD, MIXED], StubSentiment())
    assert good.label in ("positive", "very_positive")
    assert bad.label in ("negative", "very_negative")
    assert mixed.label == "mixed"
    aspects = {a.aspect: a.score for a in mixed.aspects}
    assert aspects["acting"] > 0 > aspects["pacing"] and "visual_effects" not in aspects
    assert "boring" in bad.emotions


def test_unsupported_language_is_marked_uncertain():
    result = analyze_many(
        ["Cette histoire est vraiment magnifique et les acteurs sont formidables."],
        StubSentiment())[0]
    assert result.language == "fr" and result.uncertain and result.label is None
    assert "does not support" in result.reason


def test_themes_need_several_reviewers():
    docs = ["amazing visual effects here", "the visual effects shine", "visual effects wow"]
    assert recurring_themes(docs)[0] == {"term": "visual effects", "reviews": 3}
    assert recurring_themes(docs[:2]) == []


def test_empty_aggregate_makes_no_claims():
    data = aggregate([])
    assert data["overall_label"] is None and data["mean_score"] is None and data["aspects"] == []


def reviews(*texts):
    return [NormalizedReview("tmdb", f"r{i}", f"Critic {i}", t) for i, t in enumerate(texts)]


def test_ingestion_removes_duplicates(db, titles):
    movie = titles["Paper Memory"]
    batch = reviews(GOOD, BAD) + [NormalizedReview("tmdb", "copy", "Bot", GOOD.upper())]
    assert ingest_reviews(db, movie, batch) == 2
    assert ingest_reviews(db, movie, batch) == 0


def test_pipeline_through_api(app, db, titles):
    movie = titles["Paper Memory"]
    ingest_reviews(db, movie, reviews(GOOD, GOOD + " Brilliant.", BAD, MIXED))
    db.commit()
    with make_client(app) as author, make_client(app) as reader:
        register(author, "author@example.com", "Author")
        register(reader, "reader@example.com", "Reader")
        data = ok(reader.get(f"/api/titles/{movie}/sentiment"))
        assert data["status"] == "ok" and data["analyzed_reviews"] == 4
        assert data["positive_pct"] == 50 and data["negative_pct"] == 25
        assert data["mixed_pct"] == 25 and data["small_sample"]
        assert data["sources"] == {"tmdb": 4} and data["model"]["backend"] == "stub"
        assert {"acting", "pacing"} <= {a["aspect"] for a in data["aspects"]}
        assert data["most_praised"] and data["most_criticized"]

        # a private in-app review never reaches the shared summary
        secret = "Awful and boring, a terrible mess of a film."
        saved = ok(author.put(f"/api/reviews/{movie}", json={"body": secret}))
        assert saved["review"]["sentiment"]["label"] == "very_negative"
        data = ok(reader.get(f"/api/titles/{movie}/sentiment"))
        assert data["analyzed_reviews"] == 4
        assert secret not in str(ok(reader.get(f"/api/titles/{movie}/reviews")))

        ok(author.put(f"/api/reviews/{movie}", json={"body": secret, "is_public": True}))
        data = ok(reader.get(f"/api/titles/{movie}/sentiment"))
        assert data["analyzed_reviews"] == 5
        assert data["sources"] == {"tmdb": 4, "cinemind": 1}
        listed = ok(reader.get(f"/api/titles/{movie}/reviews"))["items"]
        assert {r["source"] for r in listed} == {"tmdb", "cinemind"}
        ok(author.delete(f"/api/reviews/{movie}"))
        assert ok(reader.get(f"/api/titles/{movie}/sentiment"))["analyzed_reviews"] == 4


def test_no_reviews_and_no_model(user_client, titles):
    movie = titles["Glass Hour"]
    assert ok(user_client.get(f"/api/titles/{movie}/sentiment"))["status"] == "no_reviews"
    from app.core.config import get_settings

    set_classifier(None)
    (get_settings().models_dir / "sentiment_sklearn.joblib").unlink(missing_ok=True)
    data = ok(user_client.get(f"/api/titles/{movie}/sentiment"))
    assert data["status"] == "unavailable" and "train_models" in data["reason"]


def test_evaluation_metrics_with_a_perfect_oracle():
    class Oracle(StubSentiment):
        def predict(self, texts):
            out = np.zeros((len(texts), 5))
            for row, text in enumerate(texts):
                out[row, int(text[0])] = 1
            return out

    report = evaluate_classifier(Oracle(), [(str(i), i) for i in range(5)] * 3)
    assert report["five_class"]["accuracy"] == report["five_class"]["macro_f1"] == 1
    assert np.trace(report["five_class"]["confusion_matrix"]) == 15


def test_aspect_validation_set_and_report():
    examples = load_aspect_validation()
    assert len(examples) >= 40
    report = evaluate_aspects(StubSentiment(), examples)
    assert 0 < report["extraction"]["recall"] <= 1
    assert report["extraction"]["precision"] > 0.7
    assert report["sentiment"]["samples"] > 20


@pytest.mark.ml
def test_real_transformer_model(monkeypatch):
    from app.core.config import get_settings
    from app.ml.sentiment.classifier import TransformerSentiment

    model = TransformerSentiment(get_settings().sentiment_model)
    good, bad = analyze_many(
        ["An absolutely wonderful, moving masterpiece. I adored it.",
         "A dreadful, boring disaster. The worst film I have seen."], model)
    assert good.score > 0.3 > -0.3 > bad.score
