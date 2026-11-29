"""Application settings loaded from the environment and the root ``.env`` file."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = PROJECT_ROOT / "backend"


def default_home() -> Path:
    """Directory for volatile data, deliberately outside synced project folders."""
    local = os.environ.get("LOCALAPPDATA")
    if os.name == "nt" and local:
        return Path(local) / "CineMind"
    return Path.home() / ".cinemind"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    secret_key: str = ""
    cinemind_home: str = ""
    database_url: str = ""

    session_ttl_hours: int = 336
    cookie_secure: bool = False
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    admin_emails: str = ""
    rate_limit_enabled: bool = True

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    frontend_url: str = "http://localhost:5173"

    tmdb_read_access_token: str = ""
    tmdb_api_key: str = ""
    # "posters": TMDB supplies artwork only. "full": TMDB is also the metadata provider.
    tmdb_mode: Literal["posters", "full"] = "posters"
    tmdb_api_base_url: str = "https://api.themoviedb.org/3"
    tmdb_fallback_base_urls: str = "https://api.tmdb.org/3"
    tmdb_image_base_url: str = "https://image.tmdb.org/t/p"
    omdb_api_key: str = ""
    tvmaze_enabled: bool = True
    wikidata_enabled: bool = True
    # A URL or e-mail Wikimedia can use to reach the operator (their robot policy
    # requires it). Sent only to Wikidata and Wikipedia.
    wikimedia_contact: str = ""
    default_region: str = "IN"

    http_timeout_seconds: float = 15.0
    http_max_retries: int = 4
    cache_ttl_list_hours: int = 6
    cache_ttl_detail_hours: int = 168

    embedding_backend: str = "auto"
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    sentiment_backend: str = "auto"
    sentiment_model: str = "cardiffnlp/twitter-roberta-base-sentiment-latest"

    rec_weight_content: float = Field(0.35, ge=0)
    rec_weight_profile: float = Field(0.25, ge=0)
    rec_weight_semantic: float = Field(0.20, ge=0)
    rec_weight_collaborative: float = Field(0.10, ge=0)
    rec_weight_quality: float = Field(0.10, ge=0)
    cf_min_users: int = 5
    recency_half_life_days: float = 180.0
    exploration_ratio: float = Field(0.125, ge=0, le=0.5)

    background_jobs_enabled: bool = True
    job_poll_seconds: float = 5.0
    catalog_refresh_hours: int = 24

    @field_validator("app_env")
    @classmethod
    def _lower(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def home(self) -> Path:
        return Path(self.cinemind_home).expanduser() if self.cinemind_home else default_home()

    @property
    def data_dir(self) -> Path:
        return self.home / "data"

    @property
    def models_dir(self) -> Path:
        return self.home / "models"

    @property
    def uploads_dir(self) -> Path:
        return self.home / "uploads"

    @property
    def outbox_dir(self) -> Path:
        return self.home / "outbox"

    @property
    def sqlalchemy_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'cinemind.db').as_posix()}"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_email_set(self) -> set[str]:
        return {e.strip().lower() for e in self.admin_emails.split(",") if e.strip()}

    @property
    def tmdb_configured(self) -> bool:
        return bool(self.tmdb_read_access_token or self.tmdb_api_key)

    @property
    def tmdb_metadata_enabled(self) -> bool:
        return self.tmdb_configured and self.tmdb_mode == "full"

    @property
    def tmdb_base_urls(self) -> list[str]:
        urls = [self.tmdb_api_base_url, *self.tmdb_fallback_base_urls.split(",")]
        return list(dict.fromkeys(u.strip().rstrip("/") for u in urls if u.strip()))

    @property
    def recommendation_weights(self) -> dict[str, float]:
        return {
            "content": self.rec_weight_content,
            "profile": self.rec_weight_profile,
            "semantic": self.rec_weight_semantic,
            "collaborative": self.rec_weight_collaborative,
            "quality": self.rec_weight_quality,
        }

    def ensure_directories(self) -> None:
        for path in (self.home, self.data_dir, self.models_dir, self.uploads_dir, self.outbox_dir):
            path.mkdir(parents=True, exist_ok=True)

    def resolve_secret_key(self) -> str:
        """Return the configured secret, or a persisted random one in development."""
        if self.secret_key:
            if self.is_production and len(self.secret_key) < 32:
                raise RuntimeError("SECRET_KEY must be at least 32 characters in production.")
            return self.secret_key
        if self.is_production:
            raise RuntimeError("SECRET_KEY is required when APP_ENV=production.")
        self.ensure_directories()
        path = self.home / "secret.key"
        if not path.exists():
            path.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        self.secret_key = path.read_text(encoding="utf-8").strip()
        return self.secret_key


@lru_cache
def get_settings() -> Settings:
    # Tests set this so a developer's real .env (and API keys) is never picked up.
    ignore_file = os.environ.get("CINEMIND_IGNORE_ENV_FILE") == "1"
    settings = Settings(_env_file=None) if ignore_file else Settings()
    settings.ensure_directories()
    # Keep downloaded model weights alongside the rest of the app data.
    os.environ.setdefault("HF_HOME", str(settings.models_dir / "huggingface"))
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    # Stops transformers contacting the Hub to convert already cached weights.
    os.environ.setdefault("DISABLE_SAFETENSORS_CONVERSION", "1")
    os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
    return settings
