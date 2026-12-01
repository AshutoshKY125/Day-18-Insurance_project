"""Database engine, session factory and the declarative base for ORM models."""

from collections.abc import Iterator

from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings
from insurewise_common.db import build_engine

engine = build_engine(get_settings().database_url)

# expire_on_commit=False: objects stay readable after commit (e.g. to build the response)
# without SQLAlchemy silently issuing another SELECT for every attribute.
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Parent class of every ORM model in THIS service (its own metadata, its own tables)."""


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, always closed afterwards.

    Code after ``yield`` runs once the response is finished, even if the endpoint raised,
    so connections are always returned to the pool.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
