"""Claims officer endpoints. Admins only (gateway AND this router check the role)."""

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.deps import get_blob_store, notify_later, pdf_response, require_admin, runner
from app.database import get_db
from app.domain.state import ClaimStatus
from app.schemas import AdminClaimItem, AdminClaimOut, ClaimStats, ContactOut, DecisionIn
from app.services import admin as service
from app.services import claims as claims_service
from app.services.runner import AssessmentRunner
from insurewise_common.blob import BlobStore
from insurewise_common.fastapi_support import access_reason, forbid_self_decision
from insurewise_common.pagination import Page, PageParams
from insurewise_common.security import CurrentUser

DbDep = Annotated[Session, Depends(get_db)]
AdminDep = Annotated[CurrentUser, Depends(require_admin)]

router = APIRouter(prefix="/claims/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats", response_model=ClaimStats, summary="Queue and decision numbers")
def stats(db: DbDep) -> ClaimStats:
    return service.stats(db)


@router.get("/claims", response_model=Page[AdminClaimItem], summary="Submitted claims")
def list_claims(
    db: DbDep,
    status: ClaimStatus | None = None,
    recommendation: Annotated[str | None, Query(pattern="^(approve|reject)$")] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[AdminClaimItem]:
    return service.list_claims(
        db,
        PageParams(page=page, page_size=page_size),
        status=status.value if status else None,
        recommendation=recommendation,
        q=q,
    )


@router.get("/claims/{claim_id}", response_model=AdminClaimOut, summary="Validator dashboard")
def get_claim(claim_id: str, db: DbDep) -> AdminClaimOut:
    return service.to_admin(service.find(db, claim_id))


@router.get(
    "/claims/{claim_id}/documents/{doc_id}",
    response_class=Response,
    summary="Open a proof document",
    responses={200: {"content": {"application/pdf": {}}}},
)
def download_document(
    claim_id: str,
    doc_id: str,
    db: DbDep,
    store: Annotated[BlobStore | None, Depends(get_blob_store)],
) -> Response:
    name, data = claims_service.document_file(service.find(db, claim_id), doc_id, store)
    return pdf_response(name, data)


@router.get(
    "/claims/{claim_id}/contact",
    response_model=ContactOut,
    summary="Reveal the claimant's contact details (X-Access-Reason header required)",
    responses={400: {"description": "ACCESS_REASON_REQUIRED"}},
)
def contact(
    claim_id: str, db: DbDep, _reason: Annotated[str, Depends(access_reason)]
) -> ContactOut:
    return service.contact(service.find(db, claim_id))


@router.post(
    "/claims/{claim_id}/decision",
    response_model=AdminClaimOut,
    summary="Approve or reject (final; the customer is told by e-mail)",
    responses={
        409: {"description": "INVALID_CLAIM_STATE"},
        403: {"description": "SELF_DECISION_FORBIDDEN"},
        422: {"description": "AMOUNT_TOO_HIGH"},
    },
)
def decide(
    claim_id: str,
    body: DecisionIn,
    db: DbDep,
    officer: AdminDep,
    notify: Annotated[Callable[..., None], Depends(notify_later)],
) -> AdminClaimOut:
    claim = service.find(db, claim_id)
    forbid_self_decision(claim.user_id, officer)  # guardrail: no decisions on your own claim
    return service.decide(db, claim, body, officer.id, notify)


@router.post(
    "/claims/{claim_id}/reassess",
    response_model=AdminClaimOut,
    status_code=202,
    summary="Run the AI assessment again (e.g. after a model outage)",
)
def reassess(
    claim_id: str,
    db: DbDep,
    background: BackgroundTasks,
    run: Annotated[AssessmentRunner, Depends(runner)],
) -> AdminClaimOut:
    claim = service.start_reassessment(db, service.find(db, claim_id))
    background.add_task(run, claim.public_id)
    return service.to_admin(claim)
