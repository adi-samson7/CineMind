# Installation

## Requirements

| Tool | Version | Notes |
|---|---|---|
| Python | 3.12 or newer | Developed on 3.12 |
| Node.js | 20.19+ or 22.12+ | Developed on 24 |
| Disk | about 3 GB | Python environment ~1.1 GB, models ~1 GB, plus `node_modules` and data |
| Docker | optional | Only for PostgreSQL |

## Setup

From the project folder:

```bash
python run.py setup
```

It copies `.env.example` to `.env`, creates a virtual environment, installs Python
and JavaScript packages, creates the database, trains the fallback sentiment
model, downloads the transformer models and imports a starter catalogue. The first
run takes several minutes, mostly downloads. It is safe to run again.

| Option | Effect |
|---|---|
| `--no-ml` | Skip PyTorch and transformers; the app uses its lighter fallbacks |
| `--no-import` | Do not load titles |
| `--movies N`, `--shows N` | Size of the starter catalogue (default 500 / 250) |

### Where files go

Code stays in the project folder. Everything generated or large lives in
`CINEMIND_HOME` (default `%LOCALAPPDATA%\CineMind` on Windows, `~/.cinemind`
elsewhere), so synced folders such as OneDrive do not lock the database or hit
path-length limits.

```
CINEMIND_HOME/
  venv/      Python environment
  data/      SQLite database
  models/    model weights and trained files
  uploads/   profile pictures
  outbox/    password-reset e-mails when SMTP is not configured
  backups/   database backups
  secret.key generated development secret
```

## Configuration

Edit `.env`, then restart. Every value is optional in development; `.env.example`
documents all of them. The important ones:

| Variable | Purpose |
|---|---|
| `WIKIMEDIA_CONTACT` | A URL or e-mail sent to Wikimedia; enables keyless movie data |
| `TMDB_READ_ACCESS_TOKEN` / `TMDB_API_KEY` | TMDB. Read [DATA_PROVIDERS.md](DATA_PROVIDERS.md) first |
| `OMDB_API_KEY` | Adds IMDb ratings |
| `DEFAULT_REGION` | Country for certifications and streaming |
| `ADMIN_EMAILS` | Administrator accounts |
| `DATABASE_URL` | PostgreSQL instead of SQLite |
| `SMTP_*`, `FRONTEND_URL` | Password-reset e-mail |
| `SECRET_KEY` | Required when `APP_ENV=production` |
| `EMBEDDING_*`, `SENTIMENT_*`, `REC_WEIGHT_*` | Models and ranking weights |

After changing providers, load data:

```bash
python run.py script import_metadata                       # fill an empty or partial catalogue
python run.py script import_metadata --movies 500 --shows 0
python run.py script generate_embeddings
```

## Starting

```bash
python run.py
```

Web app: <http://localhost:5173>. API docs: <http://127.0.0.1:8000/api/docs>.
Use `--api-port` / `--web-port` if those ports are taken. Stop with `Ctrl+C`.

The API runs background jobs while it is up: list refresh, stale-title refresh,
review analysis, daily evaluation, cleanup and data-retention limits.

## PostgreSQL (optional)

```bash
docker compose up -d
```

Set in `.env` (use `127.0.0.1`, not `localhost`):

```
DATABASE_URL=postgresql+psycopg://cinemind:cinemind@127.0.0.1:5433/cinemind
```

Then `python run.py setup`. The migration enables the pgvector column and index
automatically. Existing SQLite data is not copied across.

## Password reset without e-mail

With no `SMTP_HOST`, the reset message is written to `CINEMIND_HOME/outbox`. Open
the newest file and follow its link.

## Uninstall

Delete `CINEMIND_HOME` and `frontend/node_modules`. Export your data first from
Settings if you want to keep it.

## Production note

This project targets a single local machine. Before exposing it to a network, set
`APP_ENV=production`, a strong `SECRET_KEY`, HTTPS with `COOKIE_SECURE=true`,
`CORS_ORIGINS` and `ADMIN_EMAILS`, serve `frontend/dist` and `/api` from one
origin through a reverse proxy, and replace the in-memory rate limiter if you run
more than one process.
