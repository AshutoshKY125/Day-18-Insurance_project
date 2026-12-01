"""Database setup the Flask way (scoped_session; see vehicle-status-service for details)."""

from flask import Flask
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker

from app.config import get_settings
from insurewise_common.db import build_engine

engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
db_session = scoped_session(SessionLocal)


class Base(DeclarativeBase):
    """Parent of every ORM model in notification-service."""


def init_session_cleanup(app: Flask) -> None:
    @app.teardown_appcontext
    def remove_session(_exc: BaseException | None) -> None:
        db_session.remove()
