"""Authentication request and response schemas."""

from datetime import datetime

from core.timeutils import UTCDateTime
from pydantic import BaseModel, ConfigDict, EmailStr, Field, computed_field


class CredentialsInput(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)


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
