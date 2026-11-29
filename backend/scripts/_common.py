"""Shared setup so scripts can be run from any directory."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import get_settings  # noqa: E402
from app.core.logging import configure_logging  # noqa: E402

configure_logging()
settings = get_settings()
