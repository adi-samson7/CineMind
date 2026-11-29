# Recommendation engine

All constants below are the ones in the code.

## 1. Signals

Each title has **one** signal, derived from its current state.

Explicit opinions come first: rating (5★ = 1.0, 4★ = 0.6, 3★ = 0.05, 2★ = −0.6,
1★ = −1.0), reaction (loved 1.0, liked 0.65, okay 0.05, disliked −0.9) and, if
neither exists, onboarding choice (±0.8). With both a rating and a reaction the
newer counts 70%. Favourite (+0.3) and rewatches (+0.2 each, up to three) add to a
positive opinion.

Without an opinion, behaviour is used: favourite 0.8, watchlist 0.25, watched 0.1,
completed 0.25, watching 0.15, rewatching 0.5, dropped −0.45, rewatches +0.4 each
(up to two).
So finishing something is weak evidence, and a low rating on a finished title is
negative.

"More/less like this" adds ±0.5 (+0.2 on an existing opinion). "Not interested" and
"hidden" subtract 0.35. Values are clipped to [−1.5, 1.5].

**Recency:** `weight = value × (0.35 + 0.65 × 0.5^(age/180 days))`. Old taste fades
to 35%, never to nothing.

**Comments.** Phrases such as "too slow", "predictable", "unnecessary romance" or
"great characters" produce small trait hints (negations are ignored). Strength is
`1.8 × min(1, n/3) × n/(n+1)` for `n` distinct titles: one comment 0.3, three
agreeing comments 1.35.

## 2. Taste profile

Features are genres, keywords, directors, creators, writers, cast, companies,
language, country, decade, runtime, series type, certification and narrative
traits.

```
affinity = (positive − negative) / (positive + negative + 2)        in [−1, 1]
```

Stated preferences add evidence (genre 1.6, language 1.5, country 1.2, era / length
/ series 0.9, style answers about 1.5 on traits). Negative evidence on a broad
feature resting on a single title is halved, so one bad horror film does not
condemn horror.

You can mark an inferred trait **correct** (adds evidence) or **wrong** (removes it).
A trait is shown only with at least three supporting titles that over-represent it
compared with the catalogue, or two disliked titles, or your own statement.

### Narrative traits

Genres cannot tell apart four people who all choose "science fiction". Traits such
as *philosophical ideas*, *visual spectacle*, *emotional storytelling* and *complex
world-building* can. A trait score combines independent evidence (noisy-OR):
themes/keywords, wording in the description and reviews, semantic closeness to a
prototype description, and a weak genre prior that alone never reaches the presence
threshold of 0.45.

## 3. Components (each 0–1, 0.5 neutral)

| Component | Default weight | Definition |
|---|---:|---|
| Content | 35% | Cosine to the liked vector − 0.65 × cosine to the disliked vector − penalty for closeness to a specific disliked title, scaled by the best unseen candidate |
| Profile | 25% | Mean of the strongest affinities per feature group; traits and genres weigh most |
| Semantic | 20% | Standardised similarity to the three nearest liked titles (75%) and to your described preferences and positive reviews (25%), minus a near-dislike penalty |
| Collaborative | 10% | Rank blend of item-item similarity and implicit ALS (16 factors) |
| Quality | 10% | Vote-weighted rating and popularity percentile; popularity only when unrated |

Weights are set by `REC_WEIGHT_*`. A component without data is dropped for that
candidate and the rest renormalised. **Collaborative** needs `CF_MIN_USERS` (5)
accounts with five or more liked titles, and two other users' interest in the
candidate. Only anonymous aggregates are used.

**Cold start.** `maturity = e / (e + 4)`, where `e` counts explicit signals fully,
behavioural ones half, and up to eight stated preferences at 0.35 each. Personal
weights are multiplied by `0.7 + 0.3 × maturity` and quality is
`0.10 + 0.15 × (1 − maturity)`. New titles need no interactions: content and
semantic signals work from metadata.

Small adjustments: −0.07 for the media type you did not choose; ±0.08 × (popularity
− 0.5) for a stated mainstream or niche preference.

## 4. Match score

`match = 100 × sigmoid(8 × (score − 0.63))`, limited to 1–99, and absent when the
profile has no evidence. It is an **internal estimate of preference fit, not a
probability**. Once at least 30 recommended titles have a later rating or reaction
(with at least five of each outcome), a logistic fit replaces the two constants,
provided the score proves predictive.

## 5. Ranking

* Watched, rated, saved, favourited and rejected titles are excluded.
* **Diversity:** maximal marginal relevance (relevance 0.72) over meaning, genres,
  creators, language and decade; at most two per director. Order can therefore
  differ slightly from match order.
* **Exploration:** about one in eight picks is unfamiliar but well regarded and not
  near your dislikes, labelled "Explore".
* **Hidden gems:** less popular half of the catalogue, rated 6.8+ when rated.
* **Daily discovery:** up to five per day, stored, never repeating earlier daily
  picks; rejected ones disappear.
* **Because you liked X:** neighbours of X, re-ranked with your score.

## 6. Explanations

Built from what produced the score: a liked title with concretely shared traits,
people or themes; a trait, person, theme or genre affinity with the titles behind
it; a stated preference; similar viewers. Each carries machine-readable evidence.
If nothing personal applies, it says so.

## 7. Evaluation

`python run.py script evaluate_recommendations` (or Analytics → Run evaluation)
orders each user's activity by time, trains on the first 75% and predicts later
positives. It reports precision, recall and NDCG at K, diversity, novelty,
coverage and hidden-gem share for popularity, content-only and hybrid ranking.
Live acceptance rates come from logged recommendations.

**What has been verified:** unit and integration tests on an invented catalogue
(including four science-fiction personas diverging as expected) and a manual
sanity check with synthetic personas on real TVmaze data. **Not yet verified:**
recommendation quality for real users. There is no real history to evaluate, and
the default weights and constants are untuned starting points.
