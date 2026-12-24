import asyncio
import logging
from datetime import datetime, timedelta
from functools import wraps
from typing import List, Optional, Tuple

import sqlalchemy as sa
from sqlalchemy import Index, func
from sqlmodel import Field, SQLModel, col, select

from internal import db


class CommandLog(SQLModel, table=True):
    __table_args__ = (Index("ix_commandlog_guild_id_id", "guild_id", "id"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: Optional[int] = Field(default=None, index=True)
    time: datetime = Field(
        default_factory=db.utc_now_naive,
        nullable=False,
        index=True,
    )
    user_name: str = Field(nullable=False)
    command_content: str = Field(nullable=False)
    user_id: Optional[int] = Field(default=None, index=True)


def record_log(
    user_name: str,
    command_content: str,
    user_id: Optional[int] = None,
    guild_id: Optional[int] = None,
) -> None:
    try:
        with db.get_session() as session:
            log_entry = CommandLog(
                guild_id=guild_id,
                user_name=user_name,
                command_content=command_content,
                user_id=user_id,
            )
            session.add(log_entry)
    except Exception as e:
        logging.getLogger("model.log").error(f"Failed to record command log to database: {e}")


def list_logs(
    guild_id: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[CommandLog], int]:
    """Return paginated command logs (newest first) and total matching count."""
    safe_limit = max(1, min(limit, 200))
    safe_offset = max(0, offset)
    with db.get_read_session() as session:
        count_sql = select(func.count()).select_from(CommandLog)
        items_sql = select(CommandLog).order_by(col(CommandLog.id).desc())
        if guild_id is not None:
            count_sql = count_sql.where(CommandLog.guild_id == guild_id)
            items_sql = items_sql.where(CommandLog.guild_id == guild_id)
        total = int(session.exec(count_sql).one())
        items = list(session.exec(items_sql.offset(safe_offset).limit(safe_limit)).all())
        return items, total


def prune_old_logs(days: int = 90) -> int:
    """Delete command logs older than `days` days and return the number of rows removed."""
    if days <= 0:
        return 0
    cutoff = db.utc_now_naive() - timedelta(days=days)
    with db.get_session() as session:
        result = session.execute(sa.delete(CommandLog).where(col(CommandLog.time) < cutoff))
        return int(getattr(result, "rowcount", 0) or 0)


def log_task(task_name: str):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            await asyncio.to_thread(
                record_log,
                user_name="System",
                command_content=f"Task: {task_name}",
                user_id=None,
                guild_id=None,
            )
            return await func(*args, **kwargs)

        return wrapper

    return decorator
