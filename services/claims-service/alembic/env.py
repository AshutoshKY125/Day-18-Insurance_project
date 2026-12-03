"""Alembic environment: how migrations connect to claims-service's database.

Alembic runs this file for every command (upgrade, downgrade, revision --autogenerate).
"""

from logging.config import fileConfig

from alembic import context

from app import models  # noqa: F401 - importing registers every table on Base.metadata
from app.config import get_settings
from app.database import Base
from insurewise_common.db import UTCDateTime, build_engine

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Autogenerate compares this metadata (what the models say) with the live database
# (what actually exists) and writes the difference as a migration.
target_metadata = Base.metadata
DATABASE_URL = get_settings().database_url


def render_item(type_: str, obj: object, autogen_context: object) -> str | bool:
    """Write our custom column type as a plain SQLAlchemy type in migration files.

    A migration is a frozen piece of history: it must keep working even if app code is
    renamed or deleted later, so it must not import ``insurewise_common``. The UTC
    behaviour lives in the model layer. The database column is an ordinary timestamp.
    """
    if type_ == "type" and isinstance(obj, UTCDateTime):
        return "sa.DateTime(timezone=True)"
    return False  # False = "use Alembic's default rendering"


def _configure_kwargs() -> dict:
    return {
        "target_metadata": target_metadata,
        "render_item": render_item,
        # SQLite cannot ALTER most column properties. "Batch mode" rebuilds the table
        # (copy -> drop -> rename) instead, so the same migrations run on SQLite and Postgres.
        "render_as_batch": DATABASE_URL.startswith("sqlite"),
        "compare_type": True,  # also detect column type changes, not just new/removed columns
    }


def run_migrations_offline() -> None:
    """``alembic upgrade head --sql``: print the SQL instead of executing it (for DBA review)."""
    context.configure(url=DATABASE_URL, literal_binds=True, **_configure_kwargs())
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Connect and apply migrations inside a transaction."""
    engine = build_engine(DATABASE_URL)
    with engine.connect() as connection:
        context.configure(connection=connection, **_configure_kwargs())
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
