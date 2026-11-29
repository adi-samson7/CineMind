# CineMind

A local-first movie and series discovery app that learns your taste from ratings,
viewing and feedback, explains every recommendation, and summarises what review
text says about each title. No paid AI service is used.

> **Before you add a TMDB key:** TMDB's API terms (section 1.C) prohibit using TMDB
> APIs or content "in connection with", including for training, a machine-learning
> or AI application, and caching it for more than six months. CineMind is a
> machine-learning application. Obtain TMDB's written permission first, or use the
> keyless providers. Details in [docs/DATA_PROVIDERS.md](docs/DATA_PROVIDERS.md).

## Quick start

Needs Python 3.12+, Node.js 20.19+ and about 3 GB of disk.

```bash
python run.py setup    # environment, packages, database, models, starter catalogue
python run.py          # backend + frontend
```

Open <http://localhost:5173> and create an account, or choose **Continue as guest**
(no e-mail; can be turned into a full account later; removed after 30 days without
use). In development the first non-guest account is the administrator.

## Where movie and series data comes from

| Configuration in `.env` | Series | Movies | Posters | Audience ratings | Provider reviews and streaming |
|---|---|---|---|---|---|
| Nothing | TVmaze | none | series (TVmaze) | series only | none |
| `WIKIMEDIA_CONTACT` | TVmaze | Wikidata + Wikipedia | series (TVmaze), few movies (Wikidata) | series only | none |
| plus TMDB key, `TMDB_MODE=posters` (default) | TVmaze | Wikidata + Wikipedia | TMDB, else TVmaze or Wikidata | series only | none |
| TMDB key, `TMDB_MODE=full` | TMDB | TMDB | TMDB | yes | yes |

In posters mode only image links are taken from TMDB. They are fetched in the
background, or on demand with `python run.py script sync_posters`. TMDB's terms
(see the note above) are not limited to training, so this mode does not remove the
need for their permission.

A downloaded Kaggle `movies_metadata.csv` can also be imported; see
[data providers](docs/DATA_PROVIDERS.md). Its data originates from TMDB.

## What it does

* **Track:** watchlist, viewing status, history and rewatches, episode progress,
  half-star ratings, favourites, notes, reviews, custom lists.
* **Recommend:** content, profile, semantic, collaborative and quality signals
  combined; diversity and labelled exploration picks; a reason for each pick.
* **Learn:** likes and dislikes, recency, narrative traits (for example
  philosophical versus spectacular science fiction), your comments, your
  corrections.
* **Discover:** filters, plain-language search, eleven modes, a "help me decide"
  assistant, side-by-side comparison, hidden gems, daily picks.
* **Understand:** five-level review sentiment with aspect breakdown; a taste
  profile with its evidence and history; recommendation performance.

## Commands

| Command | Purpose |
|---|---|
| `python run.py` | Start both servers (`--reload` restarts the API on code changes) |
| `python run.py test` | Backend tests, frontend type check and tests |
| `python run.py e2e` | Browser tests (first: `cd frontend && npx playwright install chromium`) |
| `python run.py script <name>` | Run a maintenance script (no name lists them) |

## Documentation

| Document | Contents |
|---|---|
| [Installation](docs/INSTALLATION.md) | Setup, configuration, PostgreSQL |
| [Development](docs/DEVELOPMENT.md) | Layout, tests, migrations |
| [API](docs/API_DOCUMENTATION.md) | Endpoints |
| [Database schema](docs/DATABASE_SCHEMA.md) | Tables |
| [ML architecture](docs/ML_ARCHITECTURE.md) | Components and training |
| [Recommendation engine](docs/RECOMMENDATION_ENGINE.md) | How taste is learned and ranked |
| [Sentiment analysis](docs/SENTIMENT_ANALYSIS.md) | Pipeline and measured accuracy |
| [Data providers](docs/DATA_PROVIDERS.md) | Sources, licences, attribution |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common problems, backups |
| [Implementation plan](IMPLEMENTATION_PLAN.md) | Decisions and verified status |

## Known limitations

* Without TMDB in full mode there are no movie ratings, provider reviews,
  trailers or streaming data. Full mode is tested with mocked responses only.
* Without a TMDB key almost no movies have posters. Wikidata movies have no
  ratings or reviews.
* Collaborative filtering stays off until five accounts have five or more liked
  titles each, and no offline ranking evaluation exists on real usage yet.
* Match percentages are uncalibrated estimates until 30 recommended titles have
  received a rating or reaction.
* Narrative traits and aspect extraction rely on English text. TVmaze supplies no
  keywords, so traits are sparser than with richer metadata.
* The sentiment model is moderately accurate at five levels (see the sentiment
  document) and English only by default.
* Not included: TMDB image galleries, Watchmode, a licensed review source,
  an LLM-based query interpreter.
* Built for one local server: rate limits and caches live in process memory.

## Attribution

This product uses the TMDB API but is not endorsed or certified by TMDB. TV data
from [TVmaze](https://www.tvmaze.com) (CC BY-SA). Movie facts from Wikidata (CC0)
and descriptions from Wikipedia (CC BY-SA). Streaming availability, when present,
from JustWatch via TMDB. Models:
[all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2)
(Apache-2.0) and
[twitter-roberta-base-sentiment-latest](https://huggingface.co/cardiffnlp/twitter-roberta-base-sentiment-latest)
(CC BY 4.0, Cardiff NLP).
