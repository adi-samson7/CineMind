from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Display name cannot be blank.")
        return value.strip()


class LoginRequest(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=128)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(max_length=320)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=128)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(max_length=128)
    new_password: str = Field(min_length=1, max_length=128)


class DeleteAccountRequest(BaseModel):
    password: str = Field("", max_length=128)  # guests have none


class ProfileUpdate(BaseModel):
    display_name: str | None = Field(None, min_length=1, max_length=80)
    bio: str | None = Field(None, max_length=1000)
    region: str | None = Field(None, pattern=r"^[A-Za-z]{2}$")


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str
    is_admin: bool
    is_guest: bool
    bio: str
    region: str
    avatar_url: str | None
    onboarding_completed: bool
    created_at: datetime

    @classmethod
    def from_user(cls, user) -> UserOut:
        profile = user.profile
        return cls(
            id=user.id, email=user.email, display_name=user.display_name,
            is_admin=user.is_admin, is_guest=user.is_guest, bio=profile.bio, region=profile.region,
            avatar_url=f"/api/users/avatar/{profile.avatar_filename}"
            if profile.avatar_filename else None,
            onboarding_completed=profile.onboarding_completed_at is not None,
            created_at=user.created_at,
        )
