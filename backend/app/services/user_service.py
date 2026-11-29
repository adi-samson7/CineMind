"""Accounts, sessions, password recovery, profile, export and deletion."""

from __future__ import annotations

import io
import secrets
from datetime import timedelta

from PIL import Image, UnidentifiedImageError
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AuthError, ConflictError, ValidationFailed
from app.core.security import (
    hash_password,
    hash_token,
    needs_rehash,
    new_token,
    validate_password,
    verify_password,
)
from app.database.base import utcnow
from app.models import activity as a
from app.models import user as u
from app.models.metadata import Title
from app.models.ml import PreferenceHistory, RecommendationResult, UserTasteProfile
from app.services import audit
from app.services.mailer import send_mail

MAX_AVATAR_BYTES = 4 * 1024 * 1024
RESET_TTL = timedelta(minutes=45)
# Guests cannot sign in again, so their session slides while in use and the account
# is removed after this long without activity.
GUEST_TTL = timedelta(days=30)


class UserService:
    def __init__(self, db: Session):
        self.db = db

    # -- accounts --------------------------------------------------------------

    def register(self, email: str, password: str, display_name: str) -> u.User:
        email = email.strip().lower()
        validate_password(password, email)
        if self.db.scalar(select(u.User.id).where(u.User.email == email)):
            raise ConflictError("An account with this e-mail already exists.")
        settings = get_settings()
        first = not self.db.scalar(
            select(func.count()).select_from(u.User).where(u.User.is_guest.is_(False))
        )
        user = u.User(
            email=email,
            password_hash=hash_password(password),
            display_name=display_name.strip(),
            is_admin=email in settings.admin_email_set
            or (first and not settings.is_production),
            profile=u.UserProfile(region=settings.default_region[:2].upper()),
            preferences=u.UserPreference(),
        )
        self.db.add(user)
        try:
            self.db.flush()
        except IntegrityError as exc:
            raise ConflictError("An account with this e-mail already exists.") from exc
        self.db.add(UserTasteProfile(user_id=user.id, revision=1, profile={}))
        audit.record(self.db, "user.registered", user.id)
        return user

    def create_guest(self) -> u.User:
        """A temporary account with no usable credentials. Never an administrator."""
        user = u.User(
            email=f"guest-{secrets.token_hex(12)}@guest.invalid",
            password_hash=hash_password(new_token()),
            display_name="Guest",
            is_guest=True,
            is_admin=False,
            profile=u.UserProfile(region=get_settings().default_region[:2].upper()),
            preferences=u.UserPreference(),
        )
        self.db.add(user)
        self.db.flush()
        self.db.add(UserTasteProfile(user_id=user.id, revision=1, profile={}))
        audit.record(self.db, "user.guest_created", user.id)
        return user

    def upgrade_guest(self, user: u.User, email: str, password: str, display_name: str) -> None:
        """Turn a guest into a full account, keeping everything it has collected."""
        if not user.is_guest:
            raise ConflictError("This is already a full account.")
        email = email.strip().lower()
        validate_password(password, email)
        if self.db.scalar(select(u.User.id).where(u.User.email == email)):
            raise ConflictError("An account with this e-mail already exists.")
        user.email, user.password_hash = email, hash_password(password)
        user.display_name, user.is_guest = display_name.strip(), False
        user.is_admin = email in get_settings().admin_email_set
        try:
            self.db.flush()
        except IntegrityError as exc:
            raise ConflictError("An account with this e-mail already exists.") from exc
        audit.record(self.db, "user.guest_upgraded", user.id)

    def delete_inactive_guests(self) -> int:
        cutoff = utcnow() - GUEST_TTL
        recent = select(u.UserSession.user_id).where(u.UserSession.last_seen_at >= cutoff)
        guests = self.db.scalars(
            select(u.User).where(
                u.User.is_guest.is_(True), u.User.created_at < cutoff, u.User.id.not_in(recent)
            )
        ).all()
        for guest in guests:
            self.remove_avatar(guest)
            self.db.execute(delete(u.User).where(u.User.id == guest.id))
        return len(guests)

    def authenticate(self, email: str, password: str) -> u.User:
        user = self.db.scalar(select(u.User).where(u.User.email == email.strip().lower()))
        if not verify_password(password, user.password_hash if user else None):
            raise AuthError("Incorrect e-mail or password.")
        assert user is not None
        if not user.is_active:
            raise AuthError("This account is disabled.")
        if needs_rehash(user.password_hash):
            user.password_hash = hash_password(password)
        if user.email in get_settings().admin_email_set:
            user.is_admin = True
        user.last_login_at = utcnow()
        return user

    # -- sessions ---------------------------------------------------------------

    def create_session(self, user: u.User, user_agent: str = "") -> str:
        token = new_token()
        self.db.execute(
            delete(u.UserSession).where(
                u.UserSession.user_id == user.id, u.UserSession.expires_at < utcnow()
            )
        )
        self.db.add(
            u.UserSession(
                user_id=user.id, token_hash=hash_token(token), user_agent=user_agent[:300],
                expires_at=utcnow()
                + (GUEST_TTL if user.is_guest
                   else timedelta(hours=get_settings().session_ttl_hours)),
            )
        )
        self.db.flush()
        return token

    def resolve_session(self, token: str) -> u.User | None:
        session = self.db.scalar(
            select(u.UserSession).where(u.UserSession.token_hash == hash_token(token))
        )
        if session is None or session.expires_at <= utcnow():
            return None
        user = self.db.get(u.User, session.user_id)
        if utcnow() - session.last_seen_at > timedelta(minutes=10):
            session.last_seen_at = utcnow()
            if user and user.is_guest:
                session.expires_at = utcnow() + GUEST_TTL
        return user if user and user.is_active else None

    def revoke_session(self, token: str) -> None:
        self.db.execute(
            delete(u.UserSession).where(u.UserSession.token_hash == hash_token(token))
        )

    def revoke_all_sessions(self, user_id: int, keep_token: str | None = None) -> None:
        statement = delete(u.UserSession).where(u.UserSession.user_id == user_id)
        if keep_token:
            statement = statement.where(u.UserSession.token_hash != hash_token(keep_token))
        self.db.execute(statement)

    # -- passwords ----------------------------------------------------------------

    def request_password_reset(self, email: str) -> None:
        """Always succeeds from the caller's view, so accounts cannot be enumerated."""
        user = self.db.scalar(select(u.User).where(u.User.email == email.strip().lower()))
        if user is None:
            return
        token = new_token()
        self.db.execute(
            delete(u.PasswordResetToken).where(u.PasswordResetToken.user_id == user.id)
        )
        self.db.add(
            u.PasswordResetToken(
                user_id=user.id, token_hash=hash_token(token), expires_at=utcnow() + RESET_TTL
            )
        )
        link = f"{get_settings().frontend_url.rstrip('/')}/reset-password#token={token}"
        send_mail(
            user.email, "Reset your CineMind password",
            f"Use this link within 45 minutes to choose a new password:\n\n{link}\n\n"
            "If you did not request this, you can ignore this message.",
        )
        audit.record(self.db, "user.password_reset_requested", user.id)

    def reset_password(self, token: str, new_password: str) -> None:
        row = self.db.scalar(
            select(u.PasswordResetToken).where(
                u.PasswordResetToken.token_hash == hash_token(token)
            )
        )
        if row is None or row.used_at or row.expires_at <= utcnow():
            raise ValidationFailed("This reset link is invalid or has expired.")
        user = self.db.get(u.User, row.user_id)
        assert user is not None
        validate_password(new_password, user.email)
        user.password_hash = hash_password(new_password)
        row.used_at = utcnow()
        self.revoke_all_sessions(user.id)
        audit.record(self.db, "user.password_reset", user.id)

    def change_password(self, user: u.User, current: str, new: str, keep_token: str) -> None:
        if not verify_password(current, user.password_hash):
            raise ValidationFailed("Your current password is incorrect.")
        validate_password(new, user.email)
        user.password_hash = hash_password(new)
        self.revoke_all_sessions(user.id, keep_token)
        audit.record(self.db, "user.password_changed", user.id)

    # -- profile ---------------------------------------------------------------

    def set_avatar(self, user: u.User, data: bytes) -> None:
        """Validate and re-encode the image, which also strips embedded metadata."""
        if not data or len(data) > MAX_AVATAR_BYTES:
            raise ValidationFailed("Choose an image smaller than 4 MB.")
        try:
            image = Image.open(io.BytesIO(data))
            if image.format not in ("JPEG", "PNG", "WEBP", "GIF"):
                raise ValidationFailed("Use a JPEG, PNG, WebP or GIF image.")
            if image.width * image.height > 40_000_000:
                raise ValidationFailed("That image has too many pixels.")
            image = image.convert("RGB")
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
            raise ValidationFailed("That file is not a readable image.") from exc
        side = min(image.size)
        left, top = (image.width - side) // 2, (image.height - side) // 2
        image = image.crop((left, top, left + side, top + side)).resize((320, 320))
        directory = get_settings().uploads_dir / "avatars"
        directory.mkdir(parents=True, exist_ok=True)
        filename = f"{secrets.token_hex(16)}.jpg"
        image.save(directory / filename, "JPEG", quality=88)
        self.remove_avatar(user)
        user.profile.avatar_filename = filename

    def remove_avatar(self, user: u.User) -> None:
        if user.profile.avatar_filename:
            path = get_settings().uploads_dir / "avatars" / user.profile.avatar_filename
            path.unlink(missing_ok=True)
            user.profile.avatar_filename = None

    # -- data rights -----------------------------------------------------------

    def export_data(self, user: u.User) -> dict:
        def rows(model, *exclude: str, where=None) -> list[dict]:
            statement = select(model).where(
                where if where is not None else model.user_id == user.id
            )
            hidden = {"user_id", *exclude}
            out = []
            for row in self.db.scalars(statement):
                record = {
                    c.key: getattr(row, c.key)
                    for c in model.__table__.columns
                    if c.key not in hidden
                }
                if "title_id" in record:
                    title = self.db.get(Title, record["title_id"])
                    if title:
                        record |= {"title": title.title, "media_type": title.media_type,
                                   "year": title.release_year}
                out.append(record)
            return out

        lists = rows(a.UserCustomList)
        for entry in lists:
            entry["items"] = rows(
                a.UserCustomListItem, where=a.UserCustomListItem.list_id == entry["id"]
            )
        audit.record(self.db, "user.data_exported", user.id)
        return {
            "format": "cinemind-export-v1",
            "exported_at": utcnow(),
            "account": {
                "email": user.email, "display_name": user.display_name,
                "created_at": user.created_at, "bio": user.profile.bio,
                "region": user.profile.region,
            },
            "preferences": rows(u.UserPreference),
            "genre_preferences": rows(u.UserGenrePreference),
            "language_preferences": rows(u.UserLanguagePreference),
            "country_preferences": rows(u.UserCountryPreference),
            "onboarding_titles": rows(u.OnboardingTitleChoice),
            "ratings": rows(a.UserRating),
            "reviews": rows(a.UserReview),
            "watchlist": rows(a.UserWatchlistItem),
            "watch_history": rows(a.UserWatchEvent),
            "title_status": rows(a.UserTitleStatus),
            "episode_progress": rows(a.UserEpisodeProgress),
            "favorites": rows(a.UserFavorite),
            "custom_lists": lists,
            "notes": rows(a.UserNote),
            "feedback": rows(a.RecommendationFeedback),
            "taste_profile": rows(UserTasteProfile),
            "preference_history": rows(PreferenceHistory),
            "recommendations_shown": rows(RecommendationResult),
        }

    def delete_account(self, user: u.User, password: str) -> None:
        if not user.is_guest and not verify_password(password, user.password_hash):
            raise ValidationFailed("Your password is incorrect.")
        self.remove_avatar(user)
        user_id = user.id
        # Every personal table references users.id with ON DELETE CASCADE.
        self.db.execute(delete(u.User).where(u.User.id == user_id))
        self.db.expunge_all()
        audit.record(self.db, "user.deleted")
