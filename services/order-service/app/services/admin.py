"""Back-office queries and actions over ALL orders (admins only; enforced in the router).

Kept apart from ``orders.py`` because every customer function there is scoped to one user,
and mixing "my orders" with "all orders" in one function is how data leaks happen.
"""

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.clients.services import Clients
from app.domain.state import STATUS_LABELS, OrderStatus
from app.models import Order
from app.schemas import AdminOrderItem, AdminOrderOut, DayStat, OrderStats
from app.services.orders import Notify, cancel_order, to_out
from insurewise_common.clock import today_ist
from insurewise_common.errors import NotFoundError
from insurewise_common.money import format_inr
from insurewise_common.pagination import Page, PageParams
from insurewise_common.privacy import mask_email

IST = ZoneInfo("Asia/Kolkata")
TREND_DAYS = 7
ADMIN_ACTOR = "an administrator"


def find(db: Session, public_id: str) -> Order:
    """Any order by its public id, or 404."""
    order = db.scalar(select(Order).where(Order.public_id == public_id))
    if order is None:
        raise NotFoundError("Order not found.", code="ORDER_NOT_FOUND")
    return order


def stats(db: Session) -> OrderStats:
    by_status = {
        status: count
        for status, count in db.execute(select(Order.status, func.count()).group_by(Order.status))
    }
    revenue = db.scalar(
        select(func.coalesce(func.sum(Order.total_premium_paise), 0)).where(
            Order.paid_at.is_not(None)
        )
    )
    refunded = db.scalar(select(func.coalesce(func.sum(Order.refunded_paise), 0)))
    issued = db.scalar(select(func.count()).where(Order.policy_number.is_not(None)))

    # Daily trend by Indian calendar day. Few rows (7 days), so grouping in Python keeps the
    # query identical on SQLite and PostgreSQL.
    first_day = today_ist() - timedelta(days=TREND_DAYS - 1)
    days = {first_day + timedelta(days=i): [0, 0] for i in range(TREND_DAYS)}
    since = datetime.combine(first_day, time.min, tzinfo=IST)  # midnight IST, timezone-aware
    for created, paid_at, total in db.execute(
        select(Order.created_at, Order.paid_at, Order.total_premium_paise).where(
            Order.created_at >= since
        )
    ):
        day = created.astimezone(IST).date()
        if day in days:
            days[day][0] += 1
            if paid_at is not None:
                days[day][1] += total
    return OrderStats(
        orders_total=sum(by_status.values()),
        by_status=by_status,
        policies_issued=issued or 0,
        revenue_paise=revenue or 0,
        refunded_paise=refunded or 0,
        net_revenue_paise=(revenue or 0) - (refunded or 0),
        last_7_days=[DayStat(date=d, orders=v[0], revenue_paise=v[1]) for d, v in days.items()],
    )


def list_orders(
    db: Session, page: PageParams, *, status: str | None = None, q: str | None = None
) -> Page[AdminOrderItem]:
    base = select(Order)
    if status:
        base = base.where(Order.status == status)
    if q:
        like = f"%{q.strip()}%"
        base = base.where(
            or_(
                Order.order_ref.ilike(like),
                Order.policy_number.ilike(like),
                Order.buyer_name.ilike(like),
                Order.buyer_email.ilike(like),
                Order.product_name.ilike(like),
            )
        )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    rows = db.scalars(
        base.order_by(Order.created_at.desc(), Order.id.desc())
        .offset(page.offset)
        .limit(page.page_size)
    )
    items = [
        AdminOrderItem(
            id=o.public_id,
            order_ref=o.order_ref or "",
            status=o.status,
            status_label=STATUS_LABELS[OrderStatus(o.status)],
            product_name=o.product_name,
            total_display=format_inr(o.total_premium_paise),
            policy_number=o.policy_number,
            created_at=o.created_at,
            user_id=o.user_id,
            buyer_name=o.buyer_name,
            buyer_email=mask_email(o.buyer_email),
            insurer_name=o.insurer_name,
            category=o.category,
            total_premium_paise=o.total_premium_paise,
            refunded_paise=o.refunded_paise,
        )
        for o in rows
    ]
    return Page[AdminOrderItem](items=items, total=total, page=page.page, page_size=page.page_size)


def _admin_out(order: Order) -> AdminOrderOut:
    return AdminOrderOut(
        **to_out(order).model_dump(),
        user_id=order.user_id,
        buyer_name=order.buyer_name,
        buyer_email=mask_email(order.buyer_email),
    )


def get_order(db: Session, public_id: str) -> AdminOrderOut:
    return _admin_out(find(db, public_id))


def cancel(db: Session, public_id: str, clients: Clients, notify: Notify) -> AdminOrderOut:
    """Same rules as the customer's cancel (free-look refund or pre-payment cancel)."""
    order = cancel_order(db, find(db, public_id), clients, notify, by=ADMIN_ACTOR)
    return _admin_out(order)
