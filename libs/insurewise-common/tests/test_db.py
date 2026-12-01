from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import ForeignKey, String, select, text
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from insurewise_common.db import UTCDateTime, build_engine, utcnow


class Base(DeclarativeBase):
    pass


class Parent(Base):
    __tablename__ = "parent"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(20))
    seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class Child(Base):
    __tablename__ = "child"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parent.id"))


@pytest.fixture
def engine():
    eng = build_engine("sqlite://")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def test_utcnow_is_aware():
    assert utcnow().tzinfo is UTC


def test_in_memory_engine_shares_one_database(engine):
    with Session(engine) as s:
        s.add(Parent(name="a"))
        s.commit()
    with Session(engine) as s:  # a NEW session still sees the row (StaticPool)
        assert s.scalar(select(Parent.name)) == "a"


def test_foreign_keys_enforced(engine):
    with Session(engine) as s:
        s.add(Child(parent_id=999))
        with pytest.raises(IntegrityError):
            s.commit()


def test_utc_datetime_round_trip_returns_aware_utc(engine):
    ist = timezone(timedelta(hours=5, minutes=30))
    local = datetime(2026, 12, 1, 15, 30, tzinfo=ist)
    with Session(engine) as s:
        s.add(Parent(id=1, name="t", seen_at=local))
        s.commit()
    with Session(engine) as s:
        value = s.get(Parent, 1).seen_at
    assert value.tzinfo == UTC
    assert value == datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


def test_naive_datetime_rejected(engine):
    with Session(engine) as s:
        s.add(Parent(name="n", seen_at=datetime(2026, 1, 1)))
        with pytest.raises(StatementError):
            s.commit()


def test_file_engine_uses_wal(tmp_path):
    eng = build_engine(f"sqlite:///{(tmp_path / 'x.db').as_posix()}")
    with eng.connect() as conn:
        assert conn.execute(text("PRAGMA journal_mode")).scalar() == "wal"
    eng.dispose()
