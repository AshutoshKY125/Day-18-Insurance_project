"""Customer endpoints (via the gateway at /api/v1/claims, login required)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)
from sqlalchemy.orm import Session

from app.api.deps import (
    clients,
    get_blob_store,
    notify_later,
    pdf_response,
    require_user,
    runner,
    settings_dep,
)
from app.clients.services import Clients
from app.config import Settings
from app.database import get_db
from app.schemas import (
    ClaimCreate,
    ClaimListItem,
    ClaimOut,
    ClaimSubmit,
    DocumentOut,
    RequirementsOut,
)
from app.services import claims as service
from app.services import documents as docs
from app.services.runner import AssessmentRunner
from insurewise_common.blob import BlobStore
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser

DbDep = Annotated[Session, Depends(get_db)]
UserDep = Annotated[CurrentUser, Depends(require_user)]
StoreDep = Annotated[BlobStore | None, Depends(get_blob_store)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]

router = APIRouter(prefix="/claims", tags=["claims"])

UPLOAD_ERRORS = {
    413: {"description": "PAYLOAD_TOO_LARGE"},
    422: {
        "description": "NOT_A_PDF, PDF_ENCRYPTED, PDF_NO_TEXT, PDF_UNREADABLE, "
        "PDF_TOO_MANY_PAGES, UNKNOWN_DOCUMENT_TYPE, TOO_MANY_DOCUMENTS"
    },
    503: {"description": "STORAGE_UNAVAILABLE"},
}
CREATE_ERRORS = {
    404: {"description": "POLICY_NOT_FOUND"},
    422: {
        "description": "INVALID_CLAIM_DETAILS, POLICY_NOT_ACTIVE, CLAIM_TYPE_NOT_ALLOWED, "
        "INCIDENT_IN_FUTURE, UNKNOWN_CLAIM_TYPE"
    },
    503: {"description": "ORDERS_UNAVAILABLE"},
}


@router.get("/requirements", response_model=RequirementsOut, summary="Claim types, fields, docs")
def requirements(response: Response, settings: SettingsDep, _: UserDep) -> RequirementsOut:
    response.headers["Cache-Control"] = "private, max-age=300"
    return service.requirements(settings.max_documents, settings.max_document_bytes)


@router.post(
    "",
    response_model=ClaimOut,
    status_code=status.HTTP_201_CREATED,
    summary="Start a claim on one of my issued policies (draft)",
    responses=CREATE_ERRORS,
)
def create_claim(
    body: ClaimCreate, db: DbDep, user: UserDep, services: Annotated[Clients, Depends(clients)]
) -> ClaimOut:
    return service.to_out(service.create(db, user.id, body, services))


@router.get("", response_model=Page[ClaimListItem], summary="My claims")
def list_claims(
    db: DbDep,
    user: UserDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[ClaimListItem]:
    return service.list_for_user(db, user.id, PageParams(page=page, page_size=page_size))


@router.get("/{claim_id}", response_model=ClaimOut, summary="One of my claims")
def get_claim(claim_id: str, db: DbDep, user: UserDep) -> ClaimOut:
    return service.to_out(service.owned(db, user.id, claim_id))


@router.delete("/{claim_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a draft")
def delete_claim(claim_id: str, db: DbDep, user: UserDep, store: StoreDep) -> Response:
    service.delete_draft(db, service.owned(db, user.id, claim_id), store)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{claim_id}/documents",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    summary="Attach one proof document (PDF) to a draft claim",
    responses=UPLOAD_ERRORS,
)
def upload_document(
    claim_id: str,
    db: DbDep,
    user: UserDep,
    store: StoreDep,
    settings: SettingsDep,
    file: Annotated[UploadFile, File(description="The proof, as a PDF (max 10 MB).")],
    doc_type: Annotated[str, Form(description="Document type key from /claims/requirements")],
) -> DocumentOut:
    data = file.file.read(settings.max_document_bytes + 1)
    docs.check_size(data, settings.max_document_bytes)
    claim = service.owned(db, user.id, claim_id)
    doc = service.add_document(
        db,
        claim,
        doc_type=doc_type,
        file_name=file.filename,
        data=data,
        store=store,
        max_documents=settings.max_documents,
        max_pages=settings.max_pages_per_document,
    )
    return service.doc_dto(doc)


@router.delete(
    "/{claim_id}/documents/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Remove a document from a draft",
)
def delete_document(
    claim_id: str, doc_id: str, db: DbDep, user: UserDep, store: StoreDep
) -> Response:
    service.remove_document(db, service.owned(db, user.id, claim_id), doc_id, store)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{claim_id}/documents/{doc_id}",
    response_class=Response,
    summary="Download one of my documents",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_document(
    claim_id: str, doc_id: str, db: DbDep, user: UserDep, store: StoreDep
) -> Response:
    name, data = service.document_file(service.owned(db, user.id, claim_id), doc_id, store)
    return pdf_response(name, data)


@router.post(
    "/{claim_id}/submit",
    response_model=ClaimOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Submit the claim (declaration required); checks run in the background",
    responses={
        409: {"description": "INVALID_CLAIM_STATE"},
        422: {"description": "DOCUMENTS_MISSING"},
    },
)
def submit_claim(
    claim_id: str,
    body: ClaimSubmit,
    db: DbDep,
    user: UserDep,
    background: BackgroundTasks,
    notify: Annotated[Callable[..., None], Depends(notify_later)],
    run: Annotated[AssessmentRunner, Depends(runner)],
) -> ClaimOut:
    claim = service.submit(db, service.owned(db, user.id, claim_id), notify)
    background.add_task(run, claim.public_id)
    return service.to_out(claim)
