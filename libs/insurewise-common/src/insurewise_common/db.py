"""SQLAlchemy helpers shared by every service that has a database.

Install with the ``[db]`` extra. The gateway has no database and never imports this module.

* :func:`build_engine` creates an engine that behaves well on both SQLite (local runs)
  and PostgreSQL (Docker).
* :class:`UTCDateTime` guarantees timezone-aware UTC datetimes on every database.
* :func:`utcnow` is the one clock every service should use.
"""

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, event
from sqlalchemy.pool import StaticPool
from sqlalchemy.types import TypeDecorator

from insurewise_common.clock import utcnow

__all__ = ["UTCDateTime", "build_engine", "is_sqlite", "utcnow"]


class UTCDateTime(TypeDecorator[datetime]):
    """A ``DateTime`` column that always stores UTC and always returns aware UTC values.

    PostgreSQL has a real ``timestamptz`` type. SQLite has no datetime type at all: it
    stores text and hands back *naive* datetimes. This decorator hides the difference, so
    ``token.expires_at < utcnow()`` works identically on both databases.
    """

    impl = DateTime(timezone=True)
    cache_ok = True  # the type has no per-instance state, so SQLAlchemy may cache it

    def process_bind_param(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetime given to a UTCDateTime column; use utcnow().")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Any) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:  # SQLite: we only ever stored UTC, so label it as UTC
            return value.replace(tzinfo=UTC)
        return value.astimezone(UTC)


def is_sqlite(url: str) -> bool:
    return url.startswith("sqlite")


def build_engine(url: str, *, echo: bool = False) -> Engine:
    """Create a SQLAlchemy engine with sensible per-database settings.

    SQLite:
      * ``check_same_thread=False``: FastAPI serves sync endpoints from a thread pool,
        so a connection may be used by a different thread than the one that opened it.
      * In-memory URLs (``sqlite://``) use ``StaticPool`` so every session shares ONE
        connection. Otherwise each new connection would see its own empty database
        (this is what tests use).
      * ``PRAGMA foreign_keys=ON``: SQLite ignores foreign keys unless asked.
      * ``PRAGMA journal_mode=WAL``: readers don't block the writer, which helps when
        several requests run at once.

    PostgreSQL:
      * ``pool_pre_ping=True``: test a pooled connection before use, because servers
        and firewalls close idle connections and the first request after a quiet period
        would otherwise fail.
    """
    if is_sqlite(url):
        in_memory = url in ("sqlite://", "sqlite:///:memory:")
        kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
        if in_memory:
            kwargs["poolclass"] = StaticPool
        engine = create_engine(url, echo=echo, **kwargs)

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            if not in_memory:
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

        return engine

    return create_engine(url, echo=echo, pool_pre_ping=True, pool_size=5, max_overflow=10)
