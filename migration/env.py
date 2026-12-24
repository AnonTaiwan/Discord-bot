import os
import sys
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from sqlalchemy import engine_from_config, pool
from sqlmodel import SQLModel

# ensure repo root is on sys.path so `internal` and `model` imports work
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import model  # noqa: E402, F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# import project DB config/URL so alembic uses the same DB as the app
try:
    import internal.db as project_db
except Exception:
    project_db = None

target_metadata = SQLModel.metadata

# Respect explicit URL overrides (ALEMBIC_DATABASE_URL or non-default sqlalchemy.url)
# so isolated dry-runs against /tmp copies never accidentally touch sqlite.db.
env_db_url = os.environ.get("ALEMBIC_DATABASE_URL")
current_url = config.get_main_option("sqlalchemy.url")
if env_db_url:
    config.set_main_option("sqlalchemy.url", env_db_url)
elif project_db is not None and (not current_url or current_url == "sqlite:///sqlite.db"):
    config.set_main_option("sqlalchemy.url", project_db.DATABASE_URL)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def _exec_sqlite_pragma(connection, pragma_sql: str):
    """Execute a SQLite PRAGMA directly on the DBAPI cursor outside any transaction."""
    dbapi_conn = connection.connection.dbapi_connection
    cursor = dbapi_conn.cursor()
    try:
        cursor.execute(pragma_sql)
        return cursor.fetchall()
    finally:
        cursor.close()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        is_sqlite = connection.dialect.name == "sqlite"
        if is_sqlite:
            _exec_sqlite_pragma(connection, "PRAGMA foreign_keys=OFF")

        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            render_as_batch=True,
        )

        try:
            with context.begin_transaction():
                context.run_migrations()
        finally:
            if is_sqlite:
                _exec_sqlite_pragma(connection, "PRAGMA foreign_keys=ON")

        if is_sqlite:
            violations = _exec_sqlite_pragma(connection, "PRAGMA foreign_key_check")
            if violations:
                raise RuntimeError(f"SQLite foreign_key_check failed after migration: {violations}")


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
