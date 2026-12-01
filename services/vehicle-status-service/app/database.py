"""Database setup, the Flask way.

FastAPI services get a session per request through ``Depends(get_db)``. Flask has no
dependency injection, so we use SQLAlchemy's ``scoped_session``: a registry that hands
each thread its own Session. Flask serves each request on one thread, so
``db_session()`` inside a request always returns that request's session. When the request
ends, ``remove()`` closes it (registered in ``init_session_cleanup``).

(The popular Flask-SQLAlchemy extension does exactly this for you. We do it by hand so the
mechanism is visible and the code matches the FastAPI services.)
"""

from flask import Flask
from sqlalchemy.orm import DeclarativeBase, scoped_session, sessionmaker

from app.config import get_settings
from insurewise_common.db import build_engine

engine = build_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
db_session = scoped_session(SessionLocal)


class Base(DeclarativeBase):
    """Parent of every ORM model in vehicle-status-service."""


def init_session_cleanup(app: Flask) -> None:
    @app.teardown_appcontext
    def remove_session(_exc: BaseException | None) -> None:
        # Runs after every request, even failed ones: closes the session and returns its
        # connection to the pool, and rolls back anything left uncommitted.
        db_session.remove()
