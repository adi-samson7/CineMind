# CineMind — Implementation Plan

Maintained as development progressed. The status in
[Development phases](#7-development-phases) records what was verified.

## 0. Repository inspection (2026-11-28)

| Item | Finding | Consequence |
|---|---|---|
| Repository | Empty directory, not a git repository | Greenfield build, nothing to preserve |
| Python | 3.12.0 and 3.13 | Target 3.12 |
| Node / npm | 24.19.0 / 11.17.0 | Current Vite and Vitest supported |
| PostgreSQL | 18 running locally, password unknown, no pgvector | SQLite default; PostgreSQL + pgvector verified in a throwaway container |
| Hardware | 16 GB RAM, 12 threads, RTX 3050 (unused) | CPU inference with small models |
| Location | Inside OneDrive | venv, database, models and uploads live in `%LOCALAPPDATA%\CineMind` |
| TMDB credentials | None configured | TMDB integration built against mocked responses |
| `api.themoviedb.org` | Intermittent TLS failures (5/6 from Python); `api.tmdb.org` 6/6 | Sticky host failover |
| TVmaze, Hugging Face | Reachable | Keyless real data for series |

### Findings during development

| Finding | Response |
|---|---|
| Wikimedia refuses automated clients without contact details | `WIKIMEDIA_CONTACT` setting; provider off until set; no personal data sent by default |
| **TMDB API terms §1.C forbid use with ML/AI applications and caching over six months** | Retention enforced in code; restriction shown in `.env`, logs, docs and README. Whether to use TMDB is the project owner's decision |
| Default sentiment model was weak on movie text | Six models measured; the best became the default |
| uvicorn reload stalls on Windows under some launchers | Reload opt-in, in its own console |
| `localhost` stalls PostgreSQL connections on Windows | Document `127.0.0.1`, add a connect timeout |

## 1. Architecture

```
React SPA (Vite)  ──/api proxy──▶  FastAPI
                                    ├─ api/routes      (thin: validation + auth)
                                    ├─ services        (business logic)
                                    ├─ ml              (pure, testable algorithms)
                                    ├─ providers       (async external APIs, cache, retry)
                                    ├─ workers         (in-process job runner)
                                    └─ SQLAlchemy ──▶ SQLite (default) | PostgreSQL + pgvector
```

Key decisions

1. **Synchronous routes and ORM, asynchronous provider I/O.** Providers use
   `httpx.AsyncClient` on one dedicated event loop, so external fetches run
   concurrently without blocking database calls inside an async loop.
2. **Server-side sessions** (random token in an `HttpOnly` cookie, HMAC hash in the
   database) instead of tokens in browser storage. State-changing requests need a
   custom header and an allowed Origin.
3. **The taste profile is a pure function of current interaction state.** One row
   per (user, title, signal kind), so repeats cannot count twice. Recomputing one
   user's profile is cheap and cannot drift.
4. **Graceful degradation.** No TMDB → TVmaze, plus Wikidata when a contact is set.
   No transformers → LSA and a scikit-learn sentiment model. Little collaborative
   data → weight redistributed.
5. **Nothing invented.** Missing ratings, posters, reviews or trending data are
   shown as missing or relabelled. Match scores come only from the documented
   formula.
6. **Narrative traits** carry the distinctions genres cannot express.

## 2. Database structure

See [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) (generated from the models).
All entities in the specification exist, plus supporting tables for sessions,
reset tokens, onboarding choices, countries, networks, videos, relations, list
entries, streaming availability and title traits.

## 3. API structure

REST under `/api`; see [docs/API_DOCUMENTATION.md](docs/API_DOCUMENTATION.md).
Routes are grouped as `auth`, `users`, `preferences`, `titles`, `search`,
`recommendations`, `activity` and `system`.

## 4. ML architecture

See [docs/ML_ARCHITECTURE.md](docs/ML_ARCHITECTURE.md).

## 5. Frontend structure

React + TypeScript + Vite + Tailwind + shadcn-style Radix components + Framer
Motion + Lucide + TanStack Query + React Router + Recharts, under
`src/{app,components,pages,hooks,services,store,types,utils,styles}`.

## 6. Dependencies

Python: `backend/requirements*.txt`. JavaScript: `frontend/package.json`. No paid
service is required.

## 7. Development phases

"Verified" means automated tests pass; the notes say what was exercised only with
test data.

| Phase | Scope | Status | Notes |
|---|---|---|---|
| 1 | Foundation, config, database, authentication | Verified | |
| 2 | Providers, metadata, caching | Partly live | TVmaze and Wikidata run live. TMDB and OMDb mocked only |
| 3 | Watchlist, ratings, history, episodes, lists, notes | Verified | |
| 4 | Content-based, taste profile, explanations, cold start | Verified | |
| 5 | Collaborative, semantic, hybrid, diversity, evaluation | Verified on test data | No real usage to evaluate; collaborative inactive locally |
| 6 | Sentiment analysis | Verified | Model measured on public data; provider reviews mocked only |
| 7 | Taste analytics | Verified | |
| 8 | Natural-language discovery, comparison, decision assistant, streaming | Verified | Streaming data needs TMDB; mocked only |
| 9 | QA and documentation | Done | See README limitations |

## 8. Testing strategy

* **Backend:** pytest, fresh database per test, invented catalogue, mocked provider
  transports, a sentiment test double.
* **ML:** similarity, learning, negative feedback, diversity, cold start,
  collaborative filtering, embeddings, sentiment; one real-model test; measured
  evaluation on public labelled data.
* **Integration:** register → onboard → recommend → like → dislike → analytics.
* **Frontend:** Vitest + Testing Library.
* **End to end:** Playwright against real servers, desktop and mobile.
* **PostgreSQL:** the backend suite against PostgreSQL 17 with pgvector.

## 9. Technical risks

| Risk | Mitigation / status |
|---|---|
| TMDB terms restrict this use | Open: owner decision, see DATA_PROVIDERS.md |
| No movie data without TMDB or a Wikimedia contact | Open until one is configured; stated in the UI |
| Recommendation constants untuned | Offline evaluation and calibration ready for real data |
| Five-level sentiment accuracy under 50% | Reported; polarity and within-one-level are stronger |
| Little collaborative data on a local install | Component gated on data sufficiency |
| SQLite write concurrency | WAL, busy timeout, commit before I/O, conflict handling |
| Single-process caches and rate limits | Documented; local use only |
| OneDrive syncing `node_modules` | Documented in troubleshooting |

## 10. Possible next steps

1. Decide the movie data source (TMDB permission, or Wikimedia contact) and verify
   it live.
2. Collect real usage, run offline evaluation, tune weights.
3. Label a set of full reviews to validate the review-level aggregation.
4. Add a multilingual sentiment model with validation data for Hindi.
