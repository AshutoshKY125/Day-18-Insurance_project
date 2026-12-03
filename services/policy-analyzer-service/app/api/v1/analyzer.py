"""Analyzer endpoints (reached through the gateway at ``/api/v1/analyzer/...``)."""

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import get_blob_store, get_gate, optional_user, require_user, settings_dep
from app.config import Settings
from app.database import get_db
from app.schemas import AnalysisListItem, AnalysisReport, PolicyTypeHint, RuleInfo
from app.services import analysis as service
from app.services.analysis import AnalysisGate
from insurewise_common.blob import BlobStore
from insurewise_common.errors import PayloadTooLargeError
from insurewise_common.headers import attachment_disposition
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser

router = APIRouter(prefix="/analyzer", tags=["analyzer"])

DbDep = Annotated[Session, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(settings_dep)]
StoreDep = Annotated[BlobStore | None, Depends(get_blob_store)]


@router.post(
    "/analyses",
    response_model=AnalysisReport,
    summary="Upload a policy PDF and get its hidden clauses explained",
    responses={
        201: {"description": "Analysed and saved to your history (logged in)"},
        413: {"description": "File larger than the limit (PAYLOAD_TOO_LARGE)"},
        422: {"description": "NOT_A_PDF, PDF_ENCRYPTED, PDF_NO_TEXT, PDF_UNREADABLE, "
              "PDF_TOO_MANY_PAGES, UNSUPPORTED_DOCUMENT"},
        503: {"description": "Too many analyses running (ANALYZER_BUSY)"},
    },
)  # fmt: skip
def create_analysis(
    response: Response,
    file: Annotated[UploadFile, File(description="The policy wording, as a PDF (max 10 MB).")],
    db: DbDep,
    settings: SettingsDep,
    gate: Annotated[AnalysisGate, Depends(get_gate)],
    user: Annotated[CurrentUser | None, Depends(optional_user)],
    store: StoreDep,
    policy_type: Annotated[PolicyTypeHint, Form()] = PolicyTypeHint.AUTO,
    keep_original: Annotated[
        bool, Form(description="Logged in only: keep a copy of the PDF to download later.")
    ] = False,
) -> AnalysisReport:
    """Guests get the report only; logged-in users also get it saved (201) to their history.

    A plain ``def``: parsing is CPU-bound, so FastAPI runs it in a worker thread and the
    event loop stays free for other requests.
    """
    # Read one byte more than allowed: if we get it, the file is too big. This never
    # loads more than limit + 1 bytes into memory, whatever the client sends.
    data = file.file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise PayloadTooLargeError(
            "The PDF is larger than 10 MB.", details={"max_bytes": settings.max_upload_bytes}
        )

    with gate.slot():
        report = service.analyse(data, file.filename, settings, hint=policy_type)

    if user is None:
        return report
    response.status_code = status.HTTP_201_CREATED
    return service.save(
        db, user.id, report, len(data), original=data if keep_original else None, store=store
    )


@router.get("/analyses", response_model=Page[AnalysisListItem], summary="My saved analyses")
def list_analyses(
    db: DbDep,
    user: Annotated[CurrentUser, Depends(require_user)],
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[AnalysisListItem]:
    return service.list_for_user(db, user.id, PageParams(page=page, page_size=page_size))


@router.get("/analyses/{analysis_id}", response_model=AnalysisReport, summary="One saved report")
def get_analysis(
    analysis_id: str, db: DbDep, user: Annotated[CurrentUser, Depends(require_user)]
) -> AnalysisReport:
    return service.get_for_user(db, user.id, analysis_id)


@router.get(
    "/analyses/{analysis_id}/original",
    summary="Download the PDF you chose to keep",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "The original PDF"},
        404: {"description": "ANALYSIS_NOT_FOUND or ORIGINAL_NOT_KEPT"},
        503: {"description": "File storage is down (STORAGE_UNAVAILABLE)"},
    },
)
def download_original(
    analysis_id: str,
    db: DbDep,
    store: StoreDep,
    user: Annotated[CurrentUser, Depends(require_user)],
) -> Response:
    file_name, data = service.original_for_user(db, user.id, analysis_id, store)
    return Response(
        content=data,
        media_type=service.PDF_CONTENT_TYPE,
        headers={
            "Content-Disposition": attachment_disposition(file_name),
            "Cache-Control": "private, no-store",
        },
    )


@router.delete(
    "/analyses/{analysis_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a saved report (right to erasure)",
)
def delete_analysis(
    analysis_id: str,
    db: DbDep,
    store: StoreDep,
    user: Annotated[CurrentUser, Depends(require_user)],
) -> Response:
    service.delete_for_user(db, user.id, analysis_id, store)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/rules", response_model=list[RuleInfo], summary="What the analyser looks for")
def rules(response: Response) -> list[RuleInfo]:
    response.headers["Cache-Control"] = "public, max-age=3600"
    return service.rules_catalogue()
