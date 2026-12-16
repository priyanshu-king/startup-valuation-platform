"""Authentication request and response schemas."""

import re
import unicodedata
from datetime import datetime

from core.timeutils import UTCDateTime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field, field_validator


class CredentialsInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


class RegisterInput(CredentialsInput):
    """Registration: credentials plus an optional name.

    The name is optional so older clients that send only email and password keep working.
    It is tidied the same way as the Account settings name: control characters removed,
    runs of whitespace collapsed, and an empty result stored as no name.
    """

    display_name: str | None = Field(default=None, max_length=80)

    @field_validator("display_name", mode="before")
    @classmethod
    def _tidy_name(cls, value):
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Name must be text.")
        cleaned = "".join(ch for ch in value if not unicodedata.category(ch).startswith("C") or ch.isspace())
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned or None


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
    message: str


class MessageResponse(BaseModel):
    message: str
