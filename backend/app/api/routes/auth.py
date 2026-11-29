from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.api.deps import DB, SESSION_COOKIE, CurrentUser, client_ip, rate_limit
from app.core.config import get_settings
from app.core.rate_limit import limiter
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.services.user_service import GUEST_TTL, UserService

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_cookie(response: Response, token: str, guest: bool = False) -> None:
    settings = get_settings()
    max_age = int(GUEST_TTL.total_seconds()) if guest else settings.session_ttl_hours * 3600
    response.set_cookie(
        SESSION_COOKIE, token, max_age=max_age, httponly=True,
        secure=settings.cookie_secure or settings.is_production, samesite="lax", path="/",
    )


@router.post("/register", status_code=201, dependencies=[rate_limit("register", 10, 3600)])
def register(body: RegisterRequest, request: Request, response: Response, db: DB) -> UserOut:
    service = UserService(db)
    user = service.register(body.email, body.password, body.display_name)
    _set_cookie(response, service.create_session(user, request.headers.get("user-agent", "")))
    return UserOut.from_user(user)


@router.post("/guest", status_code=201, dependencies=[rate_limit("guest", 10, 3600)])
def guest(request: Request, response: Response, db: DB) -> UserOut:
    service = UserService(db)
    user = service.create_guest()
    token = service.create_session(user, request.headers.get("user-agent", ""))
    _set_cookie(response, token, guest=True)
    return UserOut.from_user(user)


@router.post("/guest/upgrade", dependencies=[rate_limit("register", 10, 3600)])
def upgrade_guest(
    body: RegisterRequest, request: Request, response: Response, user: CurrentUser, db: DB
) -> UserOut:
    service = UserService(db)
    service.upgrade_guest(user, body.email, body.password, body.display_name)
    service.revoke_all_sessions(user.id)  # a fresh session replaces the guest one
    _set_cookie(response, service.create_session(user, request.headers.get("user-agent", "")))
    return UserOut.from_user(user)


@router.post("/login", dependencies=[rate_limit("login", 20, 300)])
def login(body: LoginRequest, request: Request, response: Response, db: DB) -> UserOut:
    # Second limiter per account slows distributed guessing of one password.
    limiter.check(f"login-account:{body.email.strip().lower()}:{client_ip(request)}", 8, 300)
    service = UserService(db)
    user = service.authenticate(body.email, body.password)
    _set_cookie(response, service.create_session(user, request.headers.get("user-agent", "")))
    return UserOut.from_user(user)


@router.post("/logout", status_code=204)
def logout(request: Request, db: DB) -> Response:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        UserService(db).revoke_session(token)
    response = Response(status_code=204)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut.from_user(user)


@router.post("/password/forgot", dependencies=[rate_limit("forgot", 5, 900)])
def forgot(body: ForgotPasswordRequest, db: DB) -> dict:
    UserService(db).request_password_reset(body.email)
    settings = get_settings()
    delivery = "email" if settings.smtp_host else "local_outbox"
    return {
        "message": "If an account exists for that address, a reset link has been sent.",
        "delivery": delivery,
    }


@router.post("/password/reset", dependencies=[rate_limit("reset", 10, 900)])
def reset(body: ResetPasswordRequest, db: DB) -> dict:
    UserService(db).reset_password(body.token, body.password)
    return {"message": "Password updated. Sign in with your new password."}


@router.post("/password/change", dependencies=[rate_limit("change", 10, 900)])
def change(body: ChangePasswordRequest, request: Request, user: CurrentUser, db: DB) -> dict:
    UserService(db).change_password(
        user, body.current_password, body.new_password,
        request.cookies.get(SESSION_COOKIE, ""),
    )
    return {"message": "Password changed. Other sessions were signed out."}
