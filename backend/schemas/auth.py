"""Authentication request and response schemas."""

import re
import unicodedata
from datetime import datetime

from core.timeutils import UTCDateTime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator


class LoginInput(BaseModel):
    email: EmailStr
    # Login accepts any non-empty password so Argon2 verification returns a uniform 401
    # rather than leaking the minimum length rule as a 422 before checking credentials.
    password: str = Field(min_length=1, max_length=128)


class CredentialsInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class RegisterInput(CredentialsInput):
    """Registration: credentials plus a mandatory full name.

    The name is tidied the same way as the Account settings name: control characters
    removed, runs of whitespace collapsed, and leading/trailing whitespace trimmed.
    Empty or whitespace-only names are rejected.
    """

    display_name: str = Field(..., min_length=1, max_length=80)

    @field_validator("display_name", mode="before")
    @classmethod
    def _tidy_name(cls, value):
        if value is None:
            raise ValueError("Full name is required.")
        if not isinstance(value, str):
            raise ValueError("Full name must be text.")
        cleaned = "".join(ch for ch in value if not unicodedata.category(ch).startswith("C") or ch.isspace())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            raise ValueError("Full name is required.")
        return cleaned


class EmailInput(BaseModel):
    email: EmailStr


class TokenInput(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class PasswordResetConfirm(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=12, max_length=128)


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    display_name: str | None = None
    created_at: UTCDateTime
    email_verified_at: UTCDateTime | None = None
    is_admin: bool = False
    current_plan: str = "free"
    plan_expires_at: UTCDateTime | None = None

    model_config = ConfigDict(from_attributes=True)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None


class AuthResponse(BaseModel):
    user: UserResponse
    csrf_token: str


class PendingVerificationResponse(BaseModel):
    """Registration accepted, but the address must be confirmed before signing in."""

    verification_required: bool = True
    email_sent: bool = True
    message: str


class MessageResponse(BaseModel):
    message: str
