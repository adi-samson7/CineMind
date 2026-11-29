"""Password hashing and opaque-token helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings
from app.core.errors import ValidationFailed

_hasher = PasswordHasher()
# Verified against when a login e-mail does not exist, to keep timing uniform.
_DUMMY_HASH = _hasher.hash("cinemind-timing-equalizer")

COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789", "1234567890",
    "qwerty123", "iloveyou", "11111111", "abc12345", "letmein1", "welcome1",
}


def validate_password(password: str, email: str = "") -> None:
    problems: list[str] = []
    if len(password) < 8:
        problems.append("Use at least 8 characters.")
    if len(password) > 128:
        problems.append("Use at most 128 characters.")
    if not any(c.isalpha() for c in password) or not any(not c.isalpha() for c in password):
        problems.append("Combine letters with at least one number or symbol.")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("This password is too common.")
    local = email.split("@")[0].lower()
    if len(local) >= 4 and local in password.lower():
        problems.append("Do not include your e-mail name in the password.")
    if problems:
        raise ValidationFailed(" ".join(problems), details={"password": problems})


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return password_hash is not None


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    key = get_settings().resolve_secret_key().encode()
    return hmac.new(key, token.encode(), hashlib.sha256).hexdigest()
