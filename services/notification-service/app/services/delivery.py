"""Use cases: deliver a notification (idempotently) and read a user's inbox."""

import logging
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.domain.templates import render
from app.models import Notification
from app.schemas import InboxItem, InboxMessage, NotificationRequest
from insurewise_common.clock import utcnow
from insurewise_common.errors import NotFoundError
from insurewise_common.privacy import mask_email

logger = logging.getLogger(__name__)
PREVIEW_CHARS = 120


def _write_eml(
    outbox: Path, row: Notification, html: str, mail_from: str, to_name: str | None
) -> Path:
    """The local "email provider": a standard .eml file (open it in Outlook or any mail app).

    Production would hand the same message to an email API (SES, SendGrid...). Keeping a
    real MIME message here means the switch changes only this function.
    """
    message = EmailMessage()
    message["Subject"] = row.subject
    message["From"] = mail_from
    message["To"] = formataddr((to_name or "", row.to_address))
    message["Message-ID"] = make_msgid(domain="insurewise.example")
    message.set_content(row.body_text)  # text/plain part (always readable)
    message.add_alternative(html, subtype="html")  # text/html part (nicer clients)
    outbox.mkdir(parents=True, exist_ok=True)
    path = outbox / f"{row.created_at:%Y%m%dT%H%M%S}_{row.template}_{row.public_id[:8]}.eml"
    path.write_bytes(bytes(message))
    return path


def deliver(
    db: Session, request: NotificationRequest, *, outbox: Path, mail_from: str
) -> tuple[Notification, bool]:
    """Render, record and "send" a notification. Returns (notification, created).

    Idempotent by ``dedupe_key``: a repeat of the same event returns the stored message
    (created=False) and sends nothing new.
    """
    existing = db.scalar(select(Notification).where(Notification.dedupe_key == request.dedupe_key))
    if existing is not None:
        return existing, False

    subject, text, html = render(
        request.template, request.data | {"name": request.to.name or "there"}
    )
    row = Notification(
        dedupe_key=request.dedupe_key,
        user_id=request.user_id,
        template=request.template,
        channel=request.channel,
        to_address=request.to.email,
        subject=subject,
        body_text=text,
        status="sent",
        created_at=utcnow(),
    )
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        # Two copies of the same event raced past the check above: the UNIQUE constraint
        # stopped the second. Return the winner's row.
        db.rollback()
        return db.scalar(
            select(Notification).where(Notification.dedupe_key == request.dedupe_key)
        ), False

    _write_eml(outbox, row, html, mail_from, request.to.name)
    row.sent_at = utcnow()
    db.commit()
    logger.info(
        "notification sent",
        extra={"template": row.template, "to": mask_email(row.to_address), "id": row.public_id},
    )
    return row, True


def inbox(db: Session, user_id: int, limit: int = 50) -> list[InboxItem]:
    rows = db.scalars(
        select(Notification)
        .where(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    )
    return [
        InboxItem(
            id=r.public_id,
            template=r.template,
            subject=r.subject,
            preview=" ".join(r.body_text.split())[:PREVIEW_CHARS],
            created_at=r.created_at,
        )
        for r in rows
    ]


def message(db: Session, user_id: int, public_id: str) -> InboxMessage:
    row = db.scalar(select(Notification).where(Notification.public_id == public_id))
    if row is None or row.user_id != user_id:
        raise NotFoundError("Message not found.", code="MESSAGE_NOT_FOUND")
    return InboxMessage(
        id=row.public_id,
        template=row.template,
        subject=row.subject,
        preview=" ".join(row.body_text.split())[:PREVIEW_CHARS],
        created_at=row.created_at,
        body_text=row.body_text,
    )
