# Data providers

CineMind merges providers into one internal format. Titles are matched by external
ids (including IMDb ids), otherwise by name, year and type. Higher-priority data
wins (TMDB, then TVmaze, then Wikidata); lower priority only fills gaps. No single
provider is required.

*Licence notes summarise terms checked on 2026-11-28 or stated by the provider.
They are not legal advice; read the current terms yourself.*

## TMDB: read before enabling

The [API Terms of Use](https://www.themoviedb.org/api-terms-of-use) (last updated
20 October 2023) include these restrictions:

* §1.C forbids to "Use the TMDB APIs or TMDB Content in connection with, including
  for training, a machine learning (ML) or artificial intelligence (AI) based
  Application." (§1.A reserves the same right.)
* §1.C forbids caching information from TMDB "for longer than 6 months".
* §2 requires a separate written agreement for commercial use, and lists training
  or validating an ML or AI system with TMDB content among those uses.

CineMind computes embeddings, features and rankings from catalogue metadata and
analyses review text with a model. With TMDB enabled that appears to fall within the
§1.C restriction, **even for personal use**. Options:

1. Ask TMDB for written permission before adding credentials.
2. Use TVmaze and Wikidata instead (below).
3. Do not enable the TMDB provider.

CineMind enforces the six-month limit (expired cache is never served; stale records
are refreshed or stripped). It cannot make the ML restriction go away.

### Posters only (default)

With a key set and `TMDB_MODE=posters`, CineMind looks each title up by its TMDB or
IMDb id and stores the poster and backdrop links, nothing else. TMDB artwork is
shown first; the TVmaze or Wikidata image is the fallback. Links are refreshed
after 150 days and removed after 180. Images are loaded by the browser from
`image.tmdb.org`. This keeps TMDB content out of the models, but §1.C also covers
use "in connection with" an AI application, so it still needs TMDB's permission.

### Full mode

Set `TMDB_MODE=full` as well as a key. Provides lists,
details, credits, seasons, keywords, videos, certifications, recommendations,
similar titles, reviews and streaming availability.

* Required notice, shown on the About page with TMDB's logo: *"This product uses the
  TMDB API but is not endorsed or certified by TMDB."*
* Streaming availability comes from **JustWatch** via TMDB and is shown with that
  attribution, the country, the availability type and the update date. Nothing is
  inferred, streamed or downloaded.
* Some networks fail the TLS handshake with `api.themoviedb.org`. The client fails
  over to `api.tmdb.org` (configurable with `TMDB_FALLBACK_BASE_URLS`).
* Verification status: tested with mocked responses only.

## TVmaze (series, no key)

[API](https://www.tvmaze.com/api), data licensed **CC BY-SA**; credit and link
TVmaze. Supplies series, cast, creators, seasons, episodes, schedules, images and
ratings. No keywords, reviews, vote counts or trending feed. Popularity is TVmaze's
"weight". Rate limited to 18 requests per 10 seconds.

## Wikidata and Wikipedia (movies, contact required)

Facts from Wikidata are **CC0**; introductory descriptions from Wikipedia are
**CC BY-SA 4.0**. Wikimedia's [robot policy](https://w.wiki/4wJS) requires
automated clients to identify themselves with contact details, and refuses requests
without them. Set `WIKIMEDIA_CONTACT` to a URL or e-mail you are willing to send to
Wikimedia; the provider stays off otherwise.

Supplies films, genres, directors, writers, cast, countries, languages, runtimes,
dates and IMDb ids. Posters only where a freely licensed one is on Wikimedia
Commons (each file has its own licence, shown on Commons). No audience ratings or
reviews. Popularity is the
number of Wikipedia language editions covering a film, and is labelled as such.
Verification status: a live import of 500 requested films succeeded on 2026-11-29.

### Filling gaps (credits and newer films)

```bash
python run.py script enrich_catalog
```

* **Credits:** films with no cast or crew (such as those from the Kaggle file) get
  directors, writers, composers, cinematographers, producers, up to 15 cast members
  and main subjects, matched by IMDb id. Wikidata does not reliably record billing
  order, so cast order is approximate.
* **Newer films:** films released from 2018 to today with articles in at least
  eight Wikipedia languages.

Only missing data is added and nothing is duplicated, so the command can be run
again. Posters and the recommendation index are updated at the end.

## Kaggle movie dataset (optional, offline)

`movies_metadata.csv` from Kaggle's "The Movies Dataset" adds about 45,000 films
released up to 2017 (a few later entries are mostly unreleased titles):

```bash
python run.py script import_dataset    # reads movies dataset/movies_metadata.csv
python run.py script sync_posters
python run.py script enrich_catalog    # cast and crew from Wikidata
```

Films already in the catalogue are not duplicated; only their empty fields are
filled, and records from TMDB are left unchanged. Rows without a numeric id or a
title, adult titles and repeated ids are dropped. Other missing values stay empty.
The file has no cast, crew or keywords; `enrich_catalog` adds them from Wikidata.

**Its data comes from TMDB.** Treat TMDB's restrictions (above) as applying,
whatever licence the download page states. The six-month cache limit is not
enforced on imported rows. The file is not committed to the repository.

## OMDb (optional)

Adds IMDb rating and votes by IMDb id when `OMDB_API_KEY` is set. Content is
licensed CC BY-NC 4.0 by OMDb; free keys have daily limits.

## IMDb

* **No free public API.** IMDb licenses its API and bulk data commercially,
  including through AWS Data Exchange
  ([developer documentation](https://developer.imdb.com/documentation)). Not
  integrated.
* **[Non-commercial datasets](https://developer.imdb.com/non-commercial-datasets/):**
  personal, non-commercial use under IMDb's conditions; no redistribution or
  repurposing into a public database. Optional ratings import:

  ```bash
  python run.py script import_imdb_ratings --accept-imdb-terms
  ```

* Nothing is scraped and no undocumented endpoint is used.

## Not integrated

Watchmode (streaming) and licensed review services.

## Caching and synchronisation

| Data | Kept fresh for |
|---|---|
| Provider lists and searches | 6 h to 7 days by endpoint |
| Title details | 7 days (`CACHE_TTL_DETAIL_HOURS`) |
| Anything cached | never served after 180 days |

Requests have timeouts, retries with backoff, `Retry-After` handling, rate limits
and a short circuit breaker. If a provider is down, saved data is shown with a
notice. Keys are read from the environment, sent only to their provider, and kept
out of cache entries and logs. Sync results are listed under Analytics → System
status.

```bash
python run.py script refresh_metadata
python run.py script import_metadata --search "Dark" --type tv
```
