import logging
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import event
from sqlmodel import Session, SQLModel, create_engine

from internal.config import CONFIG

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parents[1]
DB_FILENAME = CONFIG.database.filename or "sqlite.db"
DATABASE_PATH = ROOT_DIR / DB_FILENAME
DATABASE_URL = f"sqlite:///{DATABASE_PATH.as_posix()}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False, "timeout": 30},
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    dbapi_connection.isolation_level = None
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=30000;")
        cursor.execute("PRAGMA foreign_keys=ON;")
    finally:
        cursor.close()


@event.listens_for(engine, "begin")
def _begin_transaction(conn) -> None:
    if conn.info.get("read_only", False):
        conn.exec_driver_sql("BEGIN DEFERRED")
    else:
        conn.exec_driver_sql("BEGIN IMMEDIATE")


def utc_now_naive() -> datetime:
    """Return current UTC time as a naive datetime (canonical DB storage format)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def init_db() -> None:
    """Create all SQLModel tables if they do not exist yet."""
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    SQLModel.metadata.create_all(engine)


def _get_current_revision(db_path: Path) -> str | None:
    conn = sqlite3.connect(db_path)
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'")
        if not cursor.fetchone():
            return None
        cursor.execute("SELECT version_num FROM alembic_version")
        row = cursor.fetchone()
        return str(row[0]) if row else None
    finally:
        conn.close()


def _backup_sqlite_db(db_path: Path) -> Path | None:
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = db_path.with_name(f"{db_path.name}.{timestamp}.bak")
    try:
        # Pre-create backup file with owner-only permissions (0o600) so it is never world-readable
        fd = os.open(backup_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.close(fd)
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(backup_path)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        try:
            os.chmod(backup_path, 0o600)
        except OSError:
            pass
        logger.info("Created pre-migration database backup: %s", backup_path)
        return backup_path
    except Exception as exc:
        logger.warning("Failed to create pre-migration database backup %s: %s", backup_path, exc)
        return None


def run_migrations() -> None:
    # Resolve any legacy chat migrations in the database
    if DATABASE_PATH.exists():
        try:
            conn = sqlite3.connect(DATABASE_PATH)
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='alembic_version'")
                if cursor.fetchone():
                    cursor.execute("SELECT version_num FROM alembic_version")
                    row = cursor.fetchone()
                    if row:
                        current_ver = row[0]
                        if current_ver in ("3516d5f513d1", "b02ad4dee518"):
                            logger.warning(
                                "Detected reverted migration version '%s' in database. Performing self-healing clean up...",
                                current_ver,
                            )
                            cursor.execute("DROP TABLE IF EXISTS chatmessage")
                            cursor.execute("UPDATE alembic_version SET version_num = 'afd97277f96b'")
                            conn.commit()
                            logger.info("Self-healing clean up completed successfully.")
            finally:
                conn.close()
        except Exception as e:
            logger.warning("Failed to perform database self-healing checks: %s", e)

    ini_path = os.path.join(ROOT_DIR, "alembic.ini")
    alembic_cfg = Config(ini_path)

    if DATABASE_PATH.exists():
        try:
            current_rev = _get_current_revision(DATABASE_PATH)
            head_rev = ScriptDirectory.from_config(alembic_cfg).get_current_head()
            if current_rev != head_rev:
                _backup_sqlite_db(DATABASE_PATH)
        except Exception as exc:
            logger.warning("Failed to check pending database migrations before backup: %s", exc)

    logger.info("Running database migrations...")
    command.upgrade(alembic_cfg, "head")
    logger.info("Migrations complete!")


@contextmanager
def get_session() -> Iterator[Session]:
    """Yield a read-write SQLModel session bound to the shared engine (BEGIN IMMEDIATE)."""
    session = Session(engine, expire_on_commit=False)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def get_read_session() -> Iterator[Session]:
    """Yield a read-only SQLModel session using BEGIN DEFERRED for concurrent WAL reads."""
    with engine.connect() as conn:
        conn.info["read_only"] = True
        try:
            session = Session(bind=conn, expire_on_commit=False)
            try:
                yield session
            finally:
                session.close()
        finally:
            conn.info.pop("read_only", None)
