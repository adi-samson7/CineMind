# Development

## Layout

```
run.py                     setup / dev / test / e2e / script
backend/app/
  core/                    settings, security, errors, logging, rate limits
  api/routes/              thin HTTP handlers (validation, auth)
  services/                business logic
  ml/                      pure algorithms; ml/sentiment/ for reviews
  providers/               async clients, normalisation, caching
  workers/                 database-backed job queue
  database/                engine, migrations, vector store
  models/                  SQLAlchemy tables
  tests/
backend/scripts/           maintenance and training
frontend/src/
  app/  pages/  components/  hooks/  services/  store/  types/  utils/  tests/
frontend/e2e/              Playwright journeys
```

## Rules the code follows

1. Routes stay thin; logic lives in services; algorithms in `ml/` take plain data
   so they can be tested without a database.
2. Never hold a database write lock across a network call or model inference:
   commit first.
3. A user signal is stored as current state (one row per user, title and kind), so
   repeating an action cannot count twice.
4. Never invent data. Missing ratings, artwork or reviews are shown as missing.
5. Explanations must carry evidence from the profile.

## Running

```bash
python run.py --reload          # API restarts on backend changes; Vite hot-reloads
python run.py backend           # API only
python run.py frontend          # web only
```

The virtual environment's Python is `CINEMIND_HOME/venv/Scripts/python.exe`
(`venv/bin/python` on macOS and Linux). Run backend commands from `backend/`.

## Tests

| What | Command |
|---|---|
| Everything quick | `python run.py test` |
| Backend | `python -m pytest -m "not ml"` |
| Real transformer model | set `HF_HOME` to `CINEMIND_HOME/models/huggingface`, then `python -m pytest -m ml` |
| PostgreSQL + pgvector | set `TEST_DATABASE_URL=postgresql+psycopg://cinemind:cinemind@127.0.0.1:5433/cinemind` (the database is wiped), then pytest |
| Frontend | `cd frontend && npm test` and `npm run typecheck` |
| Browser journeys | `python run.py e2e`; set `E2E_SCREENSHOTS=<folder>` to capture screens |
| Lint | `ruff check app scripts` |

Backend tests use a fresh database per test, an invented catalogue
(`app/tests/catalog_fixture.py`), mocked provider transports, LSA embeddings and a
word-counting sentiment **test double**. They never read your `.env`. Browser tests
use a temporary database and, if downloaded, the real sentiment model.

## Database changes

1. Edit `app/models/`.
2. From `backend/`: `python -m alembic revision --autogenerate -m "describe it"`.
3. Review the file; keep SQLite and PostgreSQL both working.
4. `python run.py script initialize_database`.

`test_migrations_match_models_and_reverse` fails if models and migrations diverge.

## Adding a metadata provider

Implement `MetadataProvider` (`providers/base.py`) returning `NormalizedTitle`
objects, use `ProviderHttpClient` for requests, register it in
`provider_factory.py` with a priority, and add its attribution text. Add mocked
transport tests.

## Adding a narrative trait

Add a `Trait` to `ml/traits.py`. Bump `METHOD_VERSION` so stored scores are
recomputed.

## Regenerating reference docs

```bash
python run.py script generate_docs
```
