"""Customer endpoints (via the gateway at /api/v1/kyc, login required)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_blob_store, require_user, runner, settings_dep
from app.config import Settings
from app.database import get_db
from app.schemas import ApplicationCreate, ApplicationOut, RequirementsOut
from app.services import applications as service
from app.services.runner import VerificationRunner
from insurewise_common.blob import BlobStore
from insurewise_common.errors import NotFoundError
from insurewise_common.security import CurrentUser

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(require_user)]
StoreDep = Annotated[BlobStore | None, Depends(get_blob_store)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]
ImageDep = Annotated[UploadFile, File(description="JPEG, PNG or WebP photo (max 8 MB).")]

router = APIRouter(prefix="/kyc", tags=["kyc"])

IMAGE_ERRORS = {
    413: {"description": "PAYLOAD_TOO_LARGE"},
    422: {"description": "UNSUPPORTED_IMAGE, BAD_IMAGE, IMAGE_TOO_SMALL"},
    409: {"description": "KYC_SUBMITTED"},
    503: {"description": "STORAGE_UNAVAILABLE"},
}


def _read(file: UploadFile, settings: Settings) -> bytes:
    return file.file.read(settings.max_image_bytes + 1)


@router.get("/requirements", response_model=RequirementsOut, summary="ID types and limits")
def requirements(settings: SettingsDep, _: UserDep) -> RequirementsOut:
    return service.requirements(settings)


@router.get("/me", response_model=ApplicationOut, summary="My latest KYC application")
def my_application(db: DbDep, user: UserDep, settings: SettingsDep) -> ApplicationOut:
    app = service.latest_for_user(db, user.id)
    if app is None:
        raise NotFoundError("You have not started KYC yet.", code="KYC_NOT_STARTED")
    return service.to_out(app, settings)


@router.post(
    "/applications",
    response_model=ApplicationOut,
    status_code=status.HTTP_201_CREATED,
    summary="Step 1: personal details and consent (creates a draft)",
    responses={409: {"description": "KYC_EXISTS"}, 422: {"description": "INVALID_ID_NUMBER"}},
)
def create(
    body: ApplicationCreate, db: DbDep, user: UserDep, settings: SettingsDep
) -> ApplicationOut:
    return service.to_out(service.create(db, user.id, body, settings), settings)


@router.get("/applications/{app_id}", response_model=ApplicationOut, summary="One application")
def get_application(app_id: str, db: DbDep, user: UserDep, settings: SettingsDep) -> ApplicationOut:
    return service.to_out(service.owned(db, user.id, app_id), settings)


@router.delete("/applications/{app_id}", status_code=204, summary="Delete a draft and its images")
def delete(app_id: str, db: DbDep, user: UserDep, store: StoreDep) -> Response:
    service.delete_draft(db, service.owned(db, user.id, app_id), store)
    return Response(status_code=204)


@router.post(
    "/applications/{app_id}/id-document",
    response_model=ApplicationOut,
    summary="Step 2: photo of the ID (front, optionally back)",
    responses=IMAGE_ERRORS,
)
def upload_id(
    app_id: str,
    db: DbDep,
    user: UserDep,
    store: StoreDep,
    settings: SettingsDep,
    file: ImageDep,
    side: Annotated[str, Form(pattern="^(front|back)$")] = "front",
) -> ApplicationOut:
    app = service.owned(db, user.id, app_id)
    service.upload_id(db, app, f"id_{side}", _read(file, settings), store, settings)
    return service.to_out(app, settings)


@router.post(
    "/applications/{app_id}/challenge",
    response_model=ApplicationOut,
    summary="Step 3a: get a random liveness gesture for the selfie",
)
def challenge(app_id: str, db: DbDep, user: UserDep, settings: SettingsDep) -> ApplicationOut:
    app = service.issue_challenge(db, service.owned(db, user.id, app_id))
    return service.to_out(app, settings)


@router.post(
    "/applications/{app_id}/selfie",
    response_model=ApplicationOut,
    summary="Step 3b: the live selfie showing the gesture",
    responses={
        **IMAGE_ERRORS,
        422: {"description": "CHALLENGE_INVALID, CHALLENGE_EXPIRED, image errors"},
    },
)
def upload_selfie(
    app_id: str,
    db: DbDep,
    user: UserDep,
    store: StoreDep,
    settings: SettingsDep,
    file: ImageDep,
    challenge_code: Annotated[str, Form(max_length=30)],
) -> ApplicationOut:
    app = service.owned(db, user.id, app_id)
    service.upload_selfie(db, app, challenge_code, _read(file, settings), store, settings)
    return service.to_out(app, settings)


@router.post(
    "/applications/{app_id}/submit",
    response_model=ApplicationOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Step 4: submit; the AI verification runs in the background",
    responses={422: {"description": "KYC_INCOMPLETE"}, 409: {"description": "INVALID_KYC_STATE"}},
)
def submit(
    app_id: str,
    db: DbDep,
    user: UserDep,
    settings: SettingsDep,
    background: BackgroundTasks,
    run: Annotated[VerificationRunner, Depends(runner)],
) -> ApplicationOut:
    app = service.submit(db, service.owned(db, user.id, app_id))
    background.add_task(run, app.public_id)
    return service.to_out(app, settings)
