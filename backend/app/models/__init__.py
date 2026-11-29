"""Importing this package registers every table on ``Base.metadata``."""

from app.models import activity, infra, metadata, ml, sentiment, user  # noqa: F401
