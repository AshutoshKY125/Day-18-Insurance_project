"""KYC officer endpoints. Admins only (gateway AND this router check the role)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_blob_store, image_response, require_admin, runner, settings_dep
from app.config import Settings
from app.database import get_db
from app.domain.catalog import FILE_KINDS, KycStatus
from app.schemas import AdminApplicationOut, AdminItem, ContactOut, KycStats, ReviewIn
from app.services import admin as service
from app.services.applications import storage_unavailable
from app.services.runner import VerificationRunner
from insurewise_common.blob import BlobStore, BlobStoreError
from insurewise_common.errors import NotFoundError
from insurewise_common.fastapi_support import access_reason, forbid_self_decision
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser

DbDep = Annotated[Session, Depends(get_db)]
AdminDep = Annotated[CurrentUser, Depends(require_admin)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]

router = APIRouter(prefix="/kyc/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=KycStats, summary="Queue and outcome numbers")
def stats(db: DbDep) -> KycStats:
    return service.stats(db)


@router.get("/applications", response_model=Page[AdminItem], summary="Submitted applications")
def list_applications(
    db: DbDep,
    status: KycStatus | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[AdminItem]:
    return service.list_applications(
        db, PageParams(page=page, page_size=page_size), status=status.value if status else None, q=q
    )


@router.get("/applications/{app_id}", response_model=AdminApplicationOut, summary="Review view")
def get_application(app_id: str, db: DbDep, settings: SettingsDep) -> AdminApplicationOut:
    return service.to_admin(service.find(db, app_id), settings)


@router.get(
    "/applications/{app_id}/images/{kind}",
    response_class=Response,
    summary="One image (ID front/back or selfie)",
    responses={200: {"content": {"image/jpeg": {}}}},
)
def image(
    app_id: str,
    kind: str,
    db: DbDep,
    store: Annotated[BlobStore | None, Depends(get_blob_store)],
) -> Response:
    app = service.find(db, app_id)
    file = next((f for f in app.files if f.kind == kind and kind in FILE_KINDS), None)
    if file is None:
        raise NotFoundError("Image not found.", code="IMAGE_NOT_FOUND")
    if store is None:
        raise storage_unavailable()
    try:
        data = store.get(file.blob_name)
    except BlobStoreError as exc:
        raise storage_unavailable() from exc
    if data is None:
        raise NotFoundError("Image not found.", code="IMAGE_NOT_FOUND")
    return image_response(data)


@router.get(
    "/applications/{app_id}/contact",
    response_model=ContactOut,
    summary="Reveal mobile and address (X-Access-Reason header required; audited)",
    responses={400: {"description": "ACCESS_REASON_REQUIRED"}},
)
def contact(
    app_id: str,
    db: DbDep,
    officer: AdminDep,
    reason: Annotated[str, Depends(access_reason)],
) -> ContactOut:
    return service.reveal_contact(db, service.find(db, app_id), officer.id, reason)


@router.post(
    "/applications/{app_id}/review",
    response_model=AdminApplicationOut,
    summary="Verify or reject an application in manual review (final)",
    responses={
        403: {"description": "SELF_DECISION_FORBIDDEN"},
        409: {"description": "INVALID_KYC_STATE, CONCURRENT_UPDATE"},
    },
)
def review(
    app_id: str, body: ReviewIn, db: DbDep, officer: AdminDep, settings: SettingsDep
) -> AdminApplicationOut:
    found = service.find(db, app_id)
    forbid_self_decision(found.user_id, officer)  # guardrail: no decisions on your own KYC
    app = service.review(db, found, body, officer.id)
    return service.to_admin(app, settings)


@router.post(
    "/applications/{app_id}/reverify",
    response_model=AdminApplicationOut,
    status_code=202,
    summary="Run the AI verification again",
)
def reverify(
    app_id: str,
    db: DbDep,
    officer: AdminDep,
    settings: SettingsDep,
    background: BackgroundTasks,
    run: Annotated[VerificationRunner, Depends(runner)],
) -> AdminApplicationOut:
    app = service.start_reverify(db, service.find(db, app_id), officer.id)
    background.add_task(run, app.public_id)
    return service.to_admin(app, settings)
