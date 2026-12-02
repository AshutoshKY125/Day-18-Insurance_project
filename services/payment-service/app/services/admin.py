"""Back-office reads over ALL payments (admins only; enforced in the router)."""

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import PaymentIntent, Refund
from app.schemas import AdminIntentOut, PaymentStats
from insurewise_common.pagination import Page, PageParams

# Statuses in which the money was received at some point.
CAPTURED = ("succeeded", "partially_refunded", "refunded")


def stats(db: Session) -> PaymentStats:
    by_status = {
        status: count
        for status, count in db.execute(
            select(PaymentIntent.status, func.count()).group_by(PaymentIntent.status)
        )
    }
    captured = db.scalar(
        select(func.coalesce(func.sum(PaymentIntent.amount_paise), 0)).where(
            PaymentIntent.status.in_(CAPTURED)
        )
    )
    refunded = db.scalar(select(func.coalesce(func.sum(Refund.amount_paise), 0)))
    refunds = db.scalar(select(func.count()).select_from(Refund))
    return PaymentStats(
        payments_total=sum(by_status.values()),
        by_status=by_status,
        captured_paise=captured or 0,
        refunded_paise=refunded or 0,
        refunds_count=refunds or 0,
    )


def list_payments(
    db: Session, page: PageParams, *, status: str | None = None, q: str | None = None
) -> Page[AdminIntentOut]:
    base = select(PaymentIntent)
    if status:
        base = base.where(PaymentIntent.status == status)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(
            or_(
                PaymentIntent.public_id.ilike(like),
                PaymentIntent.order_ref.ilike(like),
                PaymentIntent.customer_name.ilike(like),
                PaymentIntent.description.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(PaymentIntent.created_at.desc(), PaymentIntent.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        AdminIntentOut(
            id=p.public_id,
            order_ref=p.order_ref,
            amount_paise=p.amount_paise,
            currency=p.currency,
            status=p.status,
            payment_method=p.payment_method,
            failure_code=p.failure_code,
            refunded_paise=p.refunded_paise,
            created_at=p.created_at,
            customer_id=p.customer_id,
            customer_name=p.customer_name,
            description=p.description,
            succeeded_at=p.succeeded_at,
        )
        for p in rows
    ]
    return Page[AdminIntentOut](items=items, total=total, page=page.page, page_size=page.page_size)
