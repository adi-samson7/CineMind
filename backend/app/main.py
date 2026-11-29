"""FastAPI application factory."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.routes import (
    activity,
    auth,
    preferences,
    recommendations,
    search,
    system,
    titles,
    users,
)
from app.core.config import get_settings
from app.core.errors import AppError, error_body
from app.core.logging import configure_logging
from app.database.session import get_engine
from app.workers.scheduler import Scheduler

logger = logging.getLogger("cinemind")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "x-requested-with"
MAX_BODY_BYTES = 6 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.resolve_secret_key()
    if not inspect(get_engine()).has_table("users"):
        raise RuntimeError("Database is not initialised. Run: python run.py setup")
    if not settings.tmdb_metadata_enabled:
        movies = (
            "movie data comes from Wikidata" if settings.wikimedia_contact
            else "no new movie data can be fetched"
        )
        logger.warning(
            "TMDB is not the metadata provider: %s, and there are no provider reviews or "
            "streaming data.", movies,
        )
    if settings.tmdb_configured:
        logger.warning(
            "TMDB API terms (section 1.C) restrict using TMDB content with machine-learning "
            "applications. Make sure you have TMDB's permission: see docs/DATA_PROVIDERS.md."
        )
    scheduler = Scheduler()
    if settings.background_jobs_enabled:
        scheduler.start()
    yield
    scheduler.stop()


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(
        title="CineMind API", version="1.0.0", lifespan=lifespan,
        docs_url=None if settings.is_production else "/api/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/api/openapi.json",
    )

    @app.middleware("http")
    async def security(request: Request, call_next):
        # CSRF defence: state-changing calls need a custom header (which forces a CORS
        # preflight cross-origin) and, when sent, an allowed Origin.
        if request.method not in SAFE_METHODS and request.url.path.startswith("/api"):
            origin = request.headers.get("origin")
            own = f"{request.url.scheme}://{request.url.netloc}"
            if not request.headers.get(CSRF_HEADER) or (
                origin and origin != own and origin.rstrip("/") not in settings.cors_origin_list
            ):
                return JSONResponse(
                    error_body("csrf_rejected", "Request origin could not be verified."), 403
                )
            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > MAX_BODY_BYTES:
                return JSONResponse(error_body("too_large", "Request is too large."), 413)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.add_middleware(
        CORSMiddleware, allow_origins=settings.cors_origin_list, allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Requested-With"],
    )

    @app.exception_handler(AppError)
    async def app_error(_request: Request, exc: AppError):
        headers = {}
        if exc.status_code == 429 and isinstance(exc.details, dict):
            headers["Retry-After"] = str(exc.details.get("retry_after", 60))
        return JSONResponse(
            error_body(exc.code, exc.message, exc.details), exc.status_code, headers=headers
        )

    @app.exception_handler(IntegrityError)
    async def conflicting_write(request: Request, _exc: IntegrityError):
        # Typically the same action sent twice at once; the first one has succeeded.
        logger.info("Conflicting write on %s %s", request.method, request.url.path)
        return JSONResponse(
            error_body("conflict", "That was already being saved. Please try again."), 409
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(_request: Request, exc: RequestValidationError):
        # Echo field names and messages only, never submitted values.
        details = [
            {"field": ".".join(str(p) for p in e["loc"] if p not in ("body", "query")),
             "message": e["msg"]}
            for e in exc.errors()
        ]
        message = "; ".join(f"{d['field']}: {d['message']}" for d in details[:3])
        return JSONResponse(error_body("validation_error", message, details), 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            error_body("http_error", str(exc.detail)), exc.status_code, headers=exc.headers
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            error_body("internal_error", "Something went wrong on our side."), 500
        )

    for module in (auth, users, preferences, titles, search, recommendations, activity, system):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
