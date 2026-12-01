"""Database engine, session factory and declarative base (same pattern as auth-service)."""

from collections.abc import Iterator

from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings
from insurewise_common.db import build_engine

engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    """Parent of every ORM model in catalogue-service."""


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
