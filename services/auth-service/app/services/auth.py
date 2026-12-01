"""Auth use cases: register, login, refresh, logout.

Each public function is one *unit of work*: it changes the database and commits once at
the end. If anything raises halfway, nothing is committed, so the database never holds
half a registration.
"""

import logging
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.models import RefreshToken, User, UserRole
from app.repositories import refresh_tokens as token_repo
from app.repositories import users as user_repo
from app.schemas import LoginRequest, RegisterRequest
from app.services.passwords import hash_password, verify_password_or_dummy
from app.services.tokens import create_access_token, hash_refresh_token, new_refresh_token
from insurewise_common.db import utcnow
from insurewise_common.errors import ConflictError, NotFoundError, UnauthorizedError
from insurewise_common.privacy import mask_email

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Invalid email or password."


@dataclass(frozen=True, slots=True)
class SessionTokens:
    """What a successful login/refresh hands back (converted to ``TokenPair`` by the API)."""

    access_token: str
    refresh_token: str
    expires_in: int


def _issue_tokens(
    db: Session, user: User, settings: Settings
) -> tuple[SessionTokens, RefreshToken]:
    access = create_access_token(user_id=user.id, role=user.role, settings=settings)
    raw_refresh = new_refresh_token()
    stored = token_repo.add(
        db,
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(raw_refresh),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_ttl_days),
        ),
    )
    # The raw refresh token leaves this function exactly once, in the response.
    # Only its hash is stored.
    return SessionTokens(access.token, raw_refresh, access.expires_in), stored


def register(db: Session, data: RegisterRequest, settings: Settings) -> tuple[User, SessionTokens]:
    if user_repo.get_by_email(db, data.email) is not None:
        raise ConflictError("An account with this email already exists.", code="EMAIL_TAKEN")

    user = User(
        email=data.email,
        full_name=data.full_name,
        phone=data.phone,
        password_hash=hash_password(data.password),
        role=UserRole.CUSTOMER,  # public sign-up can never create an admin
    )
    try:
        user_repo.add(db, user)
    except IntegrityError as exc:
        # Two simultaneous sign-ups with the same email can both pass the check above.
        # The UNIQUE constraint in the database is the real guarantee.
        db.rollback()
        raise ConflictError(
            "An account with this email already exists.", code="EMAIL_TAKEN"
        ) from exc

    tokens, _ = _issue_tokens(db, user, settings)
    user.last_login_at = utcnow()
    db.commit()
    logger.info("user registered", extra={"user_id": user.id, "email": mask_email(user.email)})
    return user, tokens


def login(db: Session, data: LoginRequest, settings: Settings) -> tuple[User, SessionTokens]:
    user = user_repo.get_by_email(db, data.email)
    password_ok = verify_password_or_dummy(data.password, user.password_hash if user else None)

    # One message for every failure, so the response never reveals whether the email exists.
    if user is None or not password_ok or not user.is_active:
        logger.info("login failed", extra={"email": mask_email(data.email)})
        raise UnauthorizedError(INVALID_CREDENTIALS, code="INVALID_CREDENTIALS")

    tokens, _ = _issue_tokens(db, user, settings)
    user.last_login_at = utcnow()
    db.commit()
    logger.info("login succeeded", extra={"user_id": user.id})
    return user, tokens


def refresh(db: Session, raw_refresh_token: str, settings: Settings) -> SessionTokens:
    """Exchange a refresh token for a new access + refresh pair (rotation).

    Rotation: every refresh token works once. If an old, already-used token shows up
    again, two parties hold it, so it was probably stolen. Because we cannot tell which
    party is the real user, we revoke every session of that user (reuse detection, as
    recommended by the OAuth 2.0 Security Best Current Practice, RFC 9700).
    """
    now = utcnow()
    stored = token_repo.get_by_hash(db, hash_refresh_token(raw_refresh_token))
    if stored is None:
        raise UnauthorizedError("Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    if stored.revoked_at is not None:
        revoked = token_repo.revoke_all_for_user(db, stored.user_id, now)
        db.commit()
        logger.warning(
            "refresh token reuse detected; all sessions revoked",
            extra={"user_id": stored.user_id, "revoked_sessions": revoked},
        )
        raise UnauthorizedError(
            "This session is no longer valid. Please log in again.", code="REFRESH_TOKEN_REUSED"
        )

    if stored.expires_at <= now:
        raise UnauthorizedError("Refresh token expired.", code="REFRESH_TOKEN_EXPIRED")

    user = user_repo.get_by_id(db, stored.user_id)
    if user is None or not user.is_active:
        raise UnauthorizedError("Invalid refresh token.", code="INVALID_REFRESH_TOKEN")

    tokens, replacement = _issue_tokens(db, user, settings)
    stored.revoked_at = now
    stored.replaced_by_id = replacement.id
    db.commit()
    return tokens


def logout(db: Session, raw_refresh_token: str) -> None:
    """Revoke one refresh token. Idempotent: unknown or already-revoked tokens are ignored,
    so a double-clicked "log out" never shows an error."""
    stored = token_repo.get_by_hash(db, hash_refresh_token(raw_refresh_token))
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = utcnow()
        db.commit()


def get_user(db: Session, user_id: int) -> User:
    user = user_repo.get_by_id(db, user_id)
    if user is None or not user.is_active:
        raise NotFoundError("User not found.", code="USER_NOT_FOUND")
    return user
