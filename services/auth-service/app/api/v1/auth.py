"""Public auth endpoints, reached by browsers through the gateway at ``/api/v1/auth/...``."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_notifier, require_user, settings_dep
from app.config import Settings
from app.database import get_db
from app.schemas import (
    AuthResponse,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenPair,
    UserOut,
)
from app.services import auth as auth_service
from app.services.auth import SessionTokens
from insurewise_common.notifications import NotificationClient
from insurewise_common.security import CurrentUser

router = APIRouter(prefix="/auth", tags=["auth"])

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]


def _token_pair(tokens: SessionTokens) -> TokenPair:
    return TokenPair(
        access_token=tokens.access_token,
        refresh_token=tokens.refresh_token,
        expires_in=tokens.expires_in,
    )


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an account and start a session",
    responses={409: {"description": "Email already registered (EMAIL_TAKEN)"}},
)
def register(
    body: RegisterRequest,
    db: DbDep,
    settings: SettingsDep,
    background: BackgroundTasks,
    notifier: Annotated[NotificationClient, Depends(get_notifier)],
) -> AuthResponse:
    user, tokens = auth_service.register(db, body, settings)
    # Sent AFTER the response: the new user never waits for, or fails because of, email.
    background.add_task(
        notifier.send,
        "welcome",
        dedupe_key=f"welcome:{user.id}",
        to_email=user.email,
        to_name=user.full_name,
        user_id=user.id,
    )
    return AuthResponse(user=UserOut.model_validate(user), tokens=_token_pair(tokens))


@router.post(
    "/login",
    response_model=AuthResponse,
    summary="Log in with email and password",
    responses={401: {"description": "Wrong email or password (INVALID_CREDENTIALS)"}},
)
def login(body: LoginRequest, db: DbDep, settings: SettingsDep) -> AuthResponse:
    user, tokens = auth_service.login(db, body, settings)
    return AuthResponse(user=UserOut.model_validate(user), tokens=_token_pair(tokens))


@router.post(
    "/refresh",
    response_model=TokenPair,
    summary="Swap a refresh token for a new token pair (rotation)",
)
def refresh(body: RefreshRequest, db: DbDep, settings: SettingsDep) -> TokenPair:
    return _token_pair(auth_service.refresh(db, body.refresh_token, settings))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="End a session by revoking its refresh token",
)
def logout(body: RefreshRequest, db: DbDep) -> Response:
    auth_service.logout(db, body.refresh_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=UserOut, summary="The logged-in user's profile")
def me(user: Annotated[CurrentUser, Depends(require_user)], db: DbDep) -> UserOut:
    return UserOut.model_validate(auth_service.get_user(db, user.id))
