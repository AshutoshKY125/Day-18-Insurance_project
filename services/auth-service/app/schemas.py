"""Pydantic models: the public API contract of auth-service."""

import re
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128  # an upper bound stops "hash a 10 MB password" denial-of-service


def _normalise_email(value: str) -> str:
    return value.strip().lower()


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=MAX_PASSWORD_LENGTH)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(
        default=None,
        pattern=r"^[6-9]\d{9}$",
        description="10-digit Indian mobile number without +91.",
    )

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "email": "asha.rao@example.in",
                "password": "Password@123",
                "full_name": "Asha Rao",
                "phone": "9876543210",
            }
        }
    )

    _email = field_validator("email")(_normalise_email)

    @field_validator("full_name")
    @classmethod
    def _clean_name(cls, value: str) -> str:
        cleaned = " ".join(value.split())  # collapse repeated/odd whitespace
        if len(cleaned) < 2:
            raise ValueError("full name is too short")
        return cleaned

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        # NIST SP 800-63B favours length over complex composition rules; we ask only for
        # at least one letter and one digit on top of the 8-character minimum.
        if not re.search(r"[A-Za-z]", value) or not re.search(r"\d", value):
            raise ValueError("password must contain at least one letter and one digit")
        return value


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=MAX_PASSWORD_LENGTH)

    model_config = ConfigDict(
        json_schema_extra={"example": {"email": "demo@insurewise.in", "password": "Password@123"}}
    )

    _email = field_validator("email")(_normalise_email)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=20, max_length=200)


class UserOut(BaseModel):
    # from_attributes lets Pydantic read fields from an ORM object (user.email, ...).
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    phone: str | None
    role: str
    created_at: datetime


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"  # noqa: S105 - OAuth 2.0 token type name, not a password
    expires_in: int = Field(description="Access-token lifetime in seconds.")


class AuthResponse(BaseModel):
    user: UserOut
    tokens: TokenPair


# ------------------------------------------------------------------------- admin (back office)
class RecentUser(BaseModel):
    id: int
    full_name: str
    email: str
    role: str
    created_at: datetime


class UserStats(BaseModel):
    users_total: int
    customers: int
    admins: int
    active: int
    new_last_7_days: int
    recent: list[RecentUser]  # newest sign-ups first
