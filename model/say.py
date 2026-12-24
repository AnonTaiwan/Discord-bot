from datetime import datetime
from typing import List, Optional

import sqlalchemy as sa
from sqlmodel import Field, SQLModel, col, select

from internal import db


class ScheduledMessage(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    message: str
    channel_id: int = Field(index=True)
    scheduled_at: datetime = Field(index=True)


def add_schedule(guild_id: int, message: str, channel_id: int, scheduled_at: datetime) -> ScheduledMessage:
    with db.get_session() as session:
        obj = ScheduledMessage(
            guild_id=guild_id,
            message=message,
            channel_id=channel_id,
            scheduled_at=scheduled_at,
        )
        session.add(obj)
        return obj


def get_due_scheduled(before: datetime) -> List[ScheduledMessage]:
    with db.get_read_session() as session:
        sql = select(ScheduledMessage).where(ScheduledMessage.scheduled_at <= before)
        return list(session.exec(sql).all())


def claim_schedule_by_id(schedule_id: int) -> Optional[ScheduledMessage]:
    """Atomically delete and return a scheduled message if it still exists (BEGIN IMMEDIATE)."""
    with db.get_session() as session:
        obj = session.get(ScheduledMessage, schedule_id)
        if obj is None:
            return None
        snapshot = ScheduledMessage(
            id=obj.id,
            guild_id=obj.guild_id,
            message=obj.message,
            channel_id=obj.channel_id,
            scheduled_at=obj.scheduled_at,
        )
        session.delete(obj)
        return snapshot


def remove_schedule_by_ids(ids: List[int]) -> None:
    if not ids:
        return
    with db.get_session() as session:
        session.execute(sa.delete(ScheduledMessage).where(col(ScheduledMessage.id).in_(ids)))


def list_scheduled_by_guild(guild_id: int) -> List[ScheduledMessage]:
    with db.get_read_session() as session:
        sql = select(ScheduledMessage).where(ScheduledMessage.guild_id == guild_id).order_by(col(ScheduledMessage.scheduled_at).asc())
        return list(session.exec(sql).all())


def get_schedule_by_id_for_guild(guild_id: int, _id: int) -> Optional[ScheduledMessage]:
    with db.get_read_session() as session:
        sql = select(ScheduledMessage).where(
            ScheduledMessage.guild_id == guild_id,
            ScheduledMessage.id == _id,
        )
        return session.exec(sql).first()


def remove_schedule_by_id_for_guild(guild_id: int, _id: int) -> bool:
    with db.get_session() as session:
        sql = select(ScheduledMessage).where(
            ScheduledMessage.guild_id == guild_id,
            ScheduledMessage.id == _id,
        )
        obj = session.exec(sql).first()
        if obj is None:
            return False
        session.delete(obj)
        return True


def list_all_scheduled() -> List[ScheduledMessage]:
    with db.get_read_session() as session:
        sql = select(ScheduledMessage).order_by(col(ScheduledMessage.scheduled_at).asc())
        return list(session.exec(sql).all())
