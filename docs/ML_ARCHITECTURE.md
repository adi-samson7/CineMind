# Machine-learning architecture

## Data flow

```
providers ─▶ database ─▶ catalogue index ─┐
                          · sparse features │
                          · embeddings      ├─▶ hybrid ranker ─▶ diversity ─▶ explanations
user actions ─▶ signals ─▶ taste profile ─┘
reviews ─▶ clean ─▶ language ─▶ sentences ─▶ classifier ─▶ aspects ─▶ title summary
```

## Components

| Module (`backend/app/ml/`) | Role |
|---|---|
| `catalog.py` | In-memory index; persists embeddings and trait scores |
| `features.py` | Namespaced, IDF-weighted sparse vectors plus description TF-IDF |
| `embeddings.py` | `all-MiniLM-L6-v2` (384 dimensions) or LSA fallback |
| `traits.py` | 22 narrative and style traits with evidence |
| `preference_learner.py` | Actions and comments to weighted signals |
| `user_profile_builder.py` | Signals and stated preferences to a profile |
| `content_based.py` | Content and profile-affinity scores, similar titles |
| `semantic_recommendations.py` | Meaning-based scores |
| `collaborative.py` | Item-item and implicit ALS |
| `hybrid_recommender.py` | Weighting, match score, calibration |
| `diversity.py` | Maximal marginal relevance, exploration |
| `explanations.py` | Evidence-backed reasons |
| `collections.py` | Themed collections |
| `query_parser.py` | Rule-based intent extraction |
| `evaluation.py` | Time-split offline metrics |
| `sentiment/` | Review analysis |

## When things are computed

| Artefact | Computed | Stored |
|---|---|---|
| Embeddings | when a title's text changes | `title_embeddings` |
| Traits | when text, model or review count changes | `title_traits` |
| Feature matrix | when the catalogue changes (updates throttled to 20 s) | memory |
| Taste profile | on first request after a user's revision changes | memory; summary, vectors and snapshots in the database |
| Collaborative model | when any user's revision changes | memory |
| Review sentiment | once per review text and model version | `sentiment_results` |
| Calibration | daily job, once enough feedback exists | `model_versions` |

Every interaction increments the user's profile revision; caches key on it. A
profile is rebuilt from that user's current state only. That is cheap (their
titles times features) and avoids the drift of incremental updates.

Models load in the background at server start; the sentiment model takes roughly
15 seconds on the development laptop's CPU.

## Fallbacks

| Missing | Behaviour |
|---|---|
| PyTorch / embedding model | LSA embeddings fitted on the catalogue; trait scores lose the semantic evidence |
| Sentiment transformer | TF-IDF + logistic regression trained on SST-5 |
| No sentiment model at all | Sentiment is reported unavailable (never a word list) |
| Not enough users | Collaborative weight redistributed |
| pgvector | NumPy nearest neighbours |

## Training and maintenance

```bash
python run.py script train_models                    # fallback model, downloads, calibration
python run.py script train_models --only calibration
python run.py script generate_embeddings
python run.py script evaluate_recommendations -k 10
python run.py script evaluate_sentiment
python run.py script persona_demo                    # synthetic personas on your catalogue
python run.py script persona_demo --like "Dark" "Fringe" --dislike "Friends"
```

The embedding and sentiment transformers are pre-trained and used as they are; this
project does not fine-tune them. What is fitted locally: the fallback sentiment
classifier, LSA, TF-IDF vocabularies, collaborative factors and the match-score
calibration.

## Scale

Scoring is vectorised over the whole catalogue, with a Python loop for profile
affinity. This suits thousands to tens of thousands of titles on one machine. Beyond
that, add candidate retrieval (the pgvector index is the natural first step) and
move profile affinity into sparse matrix form.
