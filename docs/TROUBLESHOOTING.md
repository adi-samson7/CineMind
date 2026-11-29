# Troubleshooting

## Slow first start with a large catalogue

The recommendation index is saved to `%LOCALAPPDATA%\CineMind\models\catalog-index.pkl`
once the catalogue has more than 5,000 titles, and reused while the catalogue is
unchanged (about a second instead of half a minute). The text model loads in the
background afterwards, so the first plain-language search may take about 15 seconds.
Deleting the file is always safe; it is rebuilt on the next start.

## Setup and start

| Symptom | Fix |
|---|---|
| "CineMind is not set up yet" | `python run.py setup` |
| Port 8000 or 5173 in use | `python run.py --api-port 8001 --web-port 5174` |
| "Database is not initialised" | `python run.py script initialize_database` |
| PyTorch fails to install | `python run.py setup --no-ml`; fallbacks are used |
| Slow or locked `node_modules` in OneDrive | Pause sync during installs, or exclude `frontend/node_modules` |
| API does not restart on edits | Start with `python run.py --reload` |

## Data

| Symptom | Cause and fix |
|---|---|
| No movies | No movie provider. Set `WIKIMEDIA_CONTACT`, or TMDB credentials after reading [DATA_PROVIDERS.md](DATA_PROVIDERS.md); restart; `python run.py script import_metadata --movies 500 --shows 0` |
| Wikimedia returns 403 | `WIKIMEDIA_CONTACT` is empty or not a real URL or e-mail |
| TMDB connection errors | Some networks break TLS to `api.themoviedb.org`; keep the fallback URL. Try another network or DNS if both fail |
| TMDB "credentials were rejected" | Check the token or key in `.env`; restart |
| "Could not be reached; showing saved information" | Provider outage; data refreshes later |
| No reviews or sentiment | Only TMDB and in-app reviews exist. Write a visible review |
| No trending list | Only TMDB supplies one; "Popular recent releases" is shown instead |
| No streaming data | Needs TMDB; availability is never guessed |

## Recommendations

| Symptom | Explanation |
|---|---|
| No match percentages | Complete onboarding or rate something |
| Collaborative signal off | Needs five users with five liked titles each |
| Order is not strictly by match | Diversity ranking and exploration picks |
| Changes not visible | Press "Recalculate" on the Recommendations page |
| First start is slow | Models load and new titles are embedded |

## Models

| Symptom | Fix |
|---|---|
| Embedding or sentiment model unavailable | Needs one download: `python run.py script train_models --only download`. Check Analytics → System status |
| Sentiment "unavailable" | `python run.py script train_models` |

## Database

* **Back up** (safe while running): `python run.py script backup_database` writes to
  `CINEMIND_HOME/backups`.
* **Restore:** stop CineMind, copy a backup over `CINEMIND_HOME/data/cinemind.db`,
  delete any `cinemind.db-wal` and `cinemind.db-shm`, start again.
* **Reset:** stop CineMind, delete the three `cinemind.db*` files, run
  `python run.py setup`.
* **"database is locked":** close other tools holding the file; keep
  `CINEMIND_HOME` out of synced folders.
* **PostgreSQL hangs connecting on Windows:** use `127.0.0.1` instead of
  `localhost`.
* **PostgreSQL backup:** `pg_dump --format=custom --file cinemind.dump <connection>`.

## Account access

Forgotten password with no e-mail configured: request a reset, then open the newest
file in `CINEMIND_HOME/outbox`.

## Tests

* Browser tests need Chromium once: `cd frontend && npx playwright install chromium`.
* Failure traces are in `frontend/test-results/`.
