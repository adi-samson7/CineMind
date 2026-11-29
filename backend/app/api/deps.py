"""Shared FastAPI dependencies: database session, current user, rate limits."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AuthError, ForbiddenError
from app.core.rate_limit import limiter
from app.database.session import get_db
from app.models.user import User
from app.services.user_service import UserService

SESSION_COOKIE = "cinemind_session"

DB = Annotated[Session, Depends(get_db, scope="function")]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def get_current_user(request: Request, db: DB) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    user = UserService(db).resolve_session(token) if token else None
    if user is None:
        raise AuthError("Please sign in to continue.")
    # Persist the sliding last-seen update before any long external call.
    db.commit()
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_admin(user: CurrentUser) -> User:
    if not user.is_admin:
        raise ForbiddenError("This action requires an administrator account.")
    return user


AdminUser = Annotated[User, Depends(get_admin)]


def rate_limit(name: str, limit: int, window: float):
    """Dependency limiting calls per client address."""

    def dependency(request: Request) -> None:
        limiter.check(f"{name}:{client_ip(request)}", limit, window)

    return Depends(dependency)
