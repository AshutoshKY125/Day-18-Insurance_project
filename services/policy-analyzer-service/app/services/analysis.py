"""Analyzer use cases: analyse an upload, save/list/get/delete reports, list rules."""

import hashlib
import logging
import re
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings
from app.engine import RULESET_VERSION
from app.engine.extractor import Finding, RuleBasedExtractor, detect_policy_type, missing_expected
from app.engine.rules import CATEGORY_LABELS, RULES, Severity
from app.engine.text import read_pdf_pages, segment
from app.models import Analysis
from app.schemas import (
    AnalysisListItem,
    AnalysisReport,
    EvidenceOut,
    FindingOut,
    MissingOut,
    PolicyTypeHint,
    RuleInfo,
    SeverityCounts,
    SummaryOut,
)
from insurewise_common.blob import BlobStore, BlobStoreError
from insurewise_common.clock import utcnow
from insurewise_common.errors import DependencyUnavailableError, NotFoundError
from insurewise_common.pagination import Page, PageParams

logger = logging.getLogger(__name__)

DISCLAIMER = (
    "This is an automated, rule-based reading of your document. It can miss or misread "
    "clauses. The policy wording and your insurer remain the final authority."
)


# ------------------------------------------------------------------------ backpressure
class AnalysisGate:
    """Limit how many PDFs are analysed at once.

    PDF parsing is CPU-heavy. Without a limit, 50 simultaneous uploads would all be slow
    and could exhaust memory. With it, the first N run at full speed and the rest wait a
    few seconds, then get "503, try again" (backpressure) instead of dragging everyone down.
    """

    def __init__(self, limit: int, wait_seconds: float) -> None:
        self._semaphore = threading.BoundedSemaphore(limit)
        self._wait = wait_seconds

    @contextmanager
    def slot(self) -> Iterator[None]:
        if not self._semaphore.acquire(timeout=self._wait):
            raise DependencyUnavailableError(
                "The analyser is busy. Please try again in a few seconds.",
                code="ANALYZER_BUSY",
                headers={"Retry-After": "5"},
            )
        try:
            yield
        finally:
            self._semaphore.release()


# --------------------------------------------------------------------------- analysis
_UNSAFE_NAME = re.compile(r"[^\w .()-]")


def safe_file_name(raw: str | None) -> str:
    """Display name only: drop any path ("C:\\x\\..\\a.pdf" -> "a.pdf") and odd characters.

    We never use the client's file name to write to disk. It is shown back to the user,
    so it is also cleaned of characters that could confuse a UI or a log line.
    """
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_NAME.sub("_", name).strip(" .") or "policy.pdf"
    return name[:120]


def _finding_out(finding: Finding) -> FindingOut:
    rule = finding.rule
    return FindingOut(
        rule_id=rule.id,
        title=finding.title,
        category=rule.category,
        category_label=CATEGORY_LABELS[rule.category],
        severity=finding.severity,
        value=finding.value.display if finding.value else None,
        explanation=finding.explanation,
        advice=rule.advice,
        confidence=finding.confidence,
        evidence=[EvidenceOut(page=e.page, quote=e.quote) for e in finding.evidence],
    )


def _summary(findings: list[Finding]) -> SummaryOut:
    counts = SeverityCounts()
    for f in findings:
        setattr(counts, f.severity.value, getattr(counts, f.severity.value) + 1)
    if counts.high:
        headline = f"{counts.high} clause(s) could cost you a lot at claim time. Read these first."
    elif counts.medium:
        headline = f"No major red flags; {counts.medium} clause(s) are worth knowing."
    else:
        headline = "No significant restrictions found in the clauses we check."
    top = [f.title for f in findings if f.severity is Severity.HIGH][:3]
    return SummaryOut(headline=headline, counts=counts, top_concerns=top)


def analyse(
    data: bytes,
    file_name: str | None,
    settings: Settings,
    *,
    hint: PolicyTypeHint = PolicyTypeHint.AUTO,
) -> AnalysisReport:
    """Run the full pipeline on raw PDF bytes. No database access."""
    started = time.perf_counter()
    pages = read_pdf_pages(data, max_pages=settings.max_pages, max_chars=settings.max_text_chars)
    text = segment(pages)
    policy_type = hint.value if hint is not PolicyTypeHint.AUTO else detect_policy_type(text)[0]
    findings = RuleBasedExtractor().extract(text, policy_type)
    missing = missing_expected(findings, policy_type)
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    logger.info(
        "policy analysed",
        extra={
            "policy_type": policy_type,
            "pages": len(pages),
            "findings": len(findings),
            "ms": elapsed_ms,
        },
    )
    return AnalysisReport(
        id=None,
        saved=False,
        file_name=safe_file_name(file_name),
        file_sha256=hashlib.sha256(data).hexdigest(),
        page_count=len(pages),
        policy_type=policy_type,
        ruleset_version=RULESET_VERSION,
        summary=_summary(findings),
        findings=[_finding_out(f) for f in findings],
        not_found=[
            MissingOut(rule_id=r.id, title=r.title, why_it_matters=r.why_it_matters)
            for r in missing
        ],
        disclaimer=DISCLAIMER,
        analysed_at=utcnow(),
        processing_ms=elapsed_ms,
    )


PDF_CONTENT_TYPE = "application/pdf"


def _storage_unavailable() -> DependencyUnavailableError:
    return DependencyUnavailableError(
        "File storage is unavailable. Please try again shortly.", code="STORAGE_UNAVAILABLE"
    )


def _original_blob_name(public_id: str) -> str:
    return f"analyses/{public_id}.pdf"


# ---------------------------------------------------------------------------- history
def save(
    db: Session,
    user_id: int,
    report: AnalysisReport,
    size_bytes: int,
    *,
    original: bytes | None = None,
    store: BlobStore | None = None,
) -> AnalysisReport:
    """Save the report; with ``original`` (the user opted in) also keep the PDF in storage.

    Keeping the PDF is an extra: if storage is off or down, the report is still saved and
    comes back with ``original_kept=False`` so the page can say so.
    """
    counts = report.summary.counts
    row = Analysis(
        user_id=user_id,
        file_name=report.file_name,
        file_sha256=report.file_sha256,
        file_size_bytes=size_bytes,
        page_count=report.page_count,
        policy_type=report.policy_type,
        ruleset_version=report.ruleset_version,
        high_count=counts.high,
        medium_count=counts.medium,
        good_count=counts.good,
        report={},
    )
    db.add(row)
    db.flush()  # generates public_id
    if original is not None and store is not None:
        name = _original_blob_name(row.public_id)
        try:
            store.put(name, original, PDF_CONTENT_TYPE)
            row.original_blob = name
        except BlobStoreError:
            logger.warning("original not kept: storage unavailable", exc_info=True)
    saved = report.model_copy(
        update={"id": row.public_id, "saved": True, "original_kept": row.original_blob is not None}
    )
    row.report = saved.model_dump(mode="json")
    db.commit()
    return saved


def list_for_user(db: Session, user_id: int, page: PageParams) -> Page[AnalysisListItem]:
    base = select(Analysis).where(Analysis.user_id == user_id)
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Analysis.created_at.desc(), Analysis.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        AnalysisListItem(
            id=r.public_id,
            file_name=r.file_name,
            policy_type=r.policy_type,
            high_count=r.high_count,
            medium_count=r.medium_count,
            good_count=r.good_count,
            original_kept=r.original_blob is not None,
            created_at=r.created_at,
        )
        for r in rows
    ]
    return Page[AnalysisListItem](
        items=items, total=total, page=page.page, page_size=page.page_size
    )


def _owned(db: Session, user_id: int, public_id: str) -> Analysis:
    row = db.scalar(select(Analysis).where(Analysis.public_id == public_id))
    # Same 404 whether it doesn't exist or belongs to someone else: never confirm that
    # another user's report exists.
    if row is None or row.user_id != user_id:
        raise NotFoundError("Analysis not found.", code="ANALYSIS_NOT_FOUND")
    return row


def get_for_user(db: Session, user_id: int, public_id: str) -> AnalysisReport:
    row = _owned(db, user_id, public_id)
    report = AnalysisReport.model_validate(row.report)
    return report.model_copy(update={"original_kept": row.original_blob is not None})


def original_for_user(
    db: Session, user_id: int, public_id: str, store: BlobStore | None
) -> tuple[str, bytes]:
    """(file name, PDF bytes) of a kept original."""
    row = _owned(db, user_id, public_id)
    if row.original_blob is None:
        raise NotFoundError("No copy of this PDF was kept.", code="ORIGINAL_NOT_KEPT")
    if store is None:
        raise _storage_unavailable()
    try:
        data = store.get(row.original_blob)
    except BlobStoreError as exc:
        raise _storage_unavailable() from exc
    if data is None:
        raise NotFoundError("The kept copy of this PDF is missing.", code="ORIGINAL_NOT_KEPT")
    return row.file_name, data


def delete_for_user(
    db: Session, user_id: int, public_id: str, store: BlobStore | None = None
) -> None:
    """Delete the report AND its kept PDF (right to erasure).

    The file goes first: if storage is down we answer 503 and keep the report, so the user
    can try again. The other order could leave an orphan PDF nobody can delete.
    """
    row = _owned(db, user_id, public_id)
    if row.original_blob is not None:
        if store is None:
            raise _storage_unavailable()
        try:
            store.delete(row.original_blob)
        except BlobStoreError as exc:
            raise _storage_unavailable() from exc
    db.delete(row)
    db.commit()


def rules_catalogue() -> list[RuleInfo]:
    return [
        RuleInfo(
            id=r.id,
            title=r.title,
            policy_types=sorted(r.policy_types),
            category=r.category,
            category_label=CATEGORY_LABELS[r.category],
            why_it_matters=r.why_it_matters,
        )
        for r in RULES
    ]
