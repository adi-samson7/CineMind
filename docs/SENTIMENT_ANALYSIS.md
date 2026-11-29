# Sentiment analysis

Summarises what review text says about a title, separately from provider star
ratings.

## Sources

* TMDB reviews (needs credentials; see [DATA_PROVIDERS.md](DATA_PROVIDERS.md)).
* Reviews written in CineMind. Only those marked visible enter a title's shared
  summary; private ones are analysed for their author.

Nothing is scraped and no review is ever generated. With no reviews, the page says
so. TVmaze and Wikidata provide none.

## Pipeline

1. Collect and store permitted text (duplicates removed by source id and content).
2. Clean HTML, Markdown, links and noise.
3. Detect language.
4. Split into sentences (NLTK Punkt).
5. Classify sentences in one batched model call.
6. Combine into a review result on five levels: very negative, negative, mixed,
   positive, very positive. A review with substantial praise **and** complaint is
   "mixed".
7. Split sentences at contrast words, find aspect mentions, score each clause.
8. Aggregate per title: shares, aspects, most praised and criticised, recurring
   phrases, emotion words, statements about expectations.
9. Store; re-analyse only when text or model changes.

**Aspects:** story, screenplay, acting, direction, cinematography, music, visual
effects, pacing, character development, ending, dialogue, world-building. An aspect
gets a sentiment only when a clause mentions it. Extraction is a term lexicon, so it
misses indirect references ("Two and a half hours feels like four").

## Model choice, measured

Five-class and polarity results on the 2,210-sentence SST-5 test split; aspect
sentiment on the project's 48-sentence set. Measured 2026-11-28 on CPU.

| Model | 5-class acc. | 5-class F1 | Within 1 level | Polarity acc. | Aspect acc. | Aspect F1 |
|---|---:|---:|---:|---:|---:|---:|
| **cardiffnlp/twitter-roberta-base-sentiment-latest** (default) | **0.461** | **0.461** | **0.893** | 0.871 | **0.933** | **0.857** |
| nlptown/bert-base-multilingual-uncased-sentiment | 0.424 | 0.420 | 0.834 | 0.835 | 0.822 | 0.668 |
| TF-IDF + logistic regression (fallback) | 0.414 | 0.409 | 0.824 | 0.829 | 0.644 | 0.546 |
| lxyuan/distilbert-base-multilingual-cased-sentiments-student | 0.369 | 0.284 | 0.754 | 0.712 | 0.444 | 0.441 |
| tabularisai/multilingual-sentiment-analysis | 0.365 | 0.325 | 0.783 | 0.782 | 0.822 | 0.717 |
| distilbert-base-uncased-finetuned-sst-2-english (binary) | 0.299 | 0.195 | 0.776 | **0.923** | 0.911 | 0.628 |

Default model detail: macro precision 0.479 and recall 0.458 (five-class). Aspect
extraction (lexicon, model independent): precision 0.978, recall 0.865, F1 0.918.
Confusion matrices are in
[reports/sentiment_active_model.json](reports/sentiment_active_model.json).

### How to read these numbers

* Exact five-level agreement is **under 50%**. Treat the levels as approximate;
  being within one level (89%) and polarity (87%) are the dependable measures.
* The aspect set is small and was written by the same author as the lexicon, so
  those figures are optimistic. Only 45 sentences contribute to aspect sentiment.
* The step that combines sentences into a review verdict, including the "mixed"
  rule, has **not** been evaluated against labelled full reviews.
* SST-5 sentences are professional-critic snippets; user reviews differ.

Reproduce:

```bash
python run.py script evaluate_sentiment
python run.py script evaluate_sentiment --model <hugging-face-id> --no-save
python run.py script evaluate_sentiment --backend sklearn --no-save
```

## Languages and uncertainty

The default model is English. Other languages are marked unsupported and left out of
the summary rather than guessed. To analyse more languages set, for example,
`SENTIMENT_MODEL=cardiffnlp/twitter-xlm-roberta-base-sentiment`. Results for
non-English text are then flagged "uncertain" and excluded from shares until
someone validates them. Aspect terms are English only.

A reading is also flagged uncertain when language confidence is low or the model is
unsure. Summaries based on fewer than five reviews are labelled indicative.
