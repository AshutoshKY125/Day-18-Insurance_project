"""Back-office numbers about users (admins only; enforced in the router)."""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import User, UserRole
from app.schemas import RecentUser, UserStats
from insurewise_common.clock import utcnow
from insurewise_common.privacy import mask_email

RECENT_USERS = 5
NEW_USER_DAYS = 7


def stats(db: Session) -> UserStats:
    by_role = dict(db.execute(select(User.role, func.count()).group_by(User.role)).all())
    active = db.scalar(select(func.count()).where(User.is_active.is_(True))) or 0
    since = utcnow() - timedelta(days=NEW_USER_DAYS)
    new = db.scalar(select(func.count()).where(User.created_at >= since)) or 0
    recent = db.scalars(
        select(User).order_by(User.created_at.desc(), User.id.desc()).limit(RECENT_USERS)
    )
    return UserStats(
        users_total=sum(by_role.values()),
        customers=by_role.get(UserRole.CUSTOMER, 0),
        admins=by_role.get(UserRole.ADMIN, 0),
        active=active,
        new_last_7_days=new,
        recent=[
            RecentUser(
                id=u.id,
                full_name=u.full_name,
                email=mask_email(u.email),  # admin views show masked e-mails
                role=u.role,
                created_at=u.created_at,
            )
            for u in recent
        ],
    )
