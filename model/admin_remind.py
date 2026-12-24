from datetime import datetime
from typing import List, Optional

from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint, delete
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, select

from internal import db
from model.guild import Guild


class AdminRemindSubscriber(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", name="uq_adminremind_guild_user"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("guild.guild_id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    user_id: int = Field(index=True, nullable=False)


class AdminRemindState(SQLModel, table=True):
    guild_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("guild.guild_id", ondelete="CASCADE"),
            primary_key=True,
        )
    )
    last_reminded_at: Optional[datetime] = Field(default=None)


def list_subscribers(guild_id: int) -> List[int]:
    with db.get_read_session() as session:
        sql = select(AdminRemindSubscriber.user_id).where(AdminRemindSubscriber.guild_id == guild_id)
        return list(session.exec(sql).all())


def is_subscribed(guild_id: int, user_id: int) -> bool:
    with db.get_read_session() as session:
        sql = select(AdminRemindSubscriber).where(
            AdminRemindSubscriber.guild_id == guild_id,
            AdminRemindSubscriber.user_id == user_id,
        )
        return session.exec(sql).first() is not None


def toggle_subscriber(guild_id: int, user_id: int) -> bool:
    """Toggle subscription for `(guild_id, user_id)` and return the new state."""
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        deleted = session.execute(
            delete(AdminRemindSubscriber).where(
                AdminRemindSubscriber.guild_id == guild_id,  # type: ignore[arg-type]
                AdminRemindSubscriber.user_id == user_id,  # type: ignore[arg-type]
            )
        )
        if deleted.rowcount and deleted.rowcount > 0:
            return False
        session.execute(
            sqlite_insert(AdminRemindSubscriber)
            .values(guild_id=guild_id, user_id=user_id)
            .on_conflict_do_nothing(
                index_elements=[AdminRemindSubscriber.guild_id, AdminRemindSubscriber.user_id],
            )
        )
        return True


def add_subscriber(guild_id: int, user_id: int) -> None:
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        stmt = (
            sqlite_insert(AdminRemindSubscriber)
            .values(guild_id=guild_id, user_id=user_id)
            .on_conflict_do_nothing(
                index_elements=[AdminRemindSubscriber.guild_id, AdminRemindSubscriber.user_id],
            )
        )
        session.execute(stmt)


def remove_subscriber(guild_id: int, user_id: int) -> None:
    with db.get_session() as session:
        session.execute(
            delete(AdminRemindSubscriber).where(
                AdminRemindSubscriber.guild_id == guild_id,  # type: ignore[arg-type]
                AdminRemindSubscriber.user_id == user_id,  # type: ignore[arg-type]
            )
        )


def get_last_reminded_at(guild_id: int) -> Optional[datetime]:
    with db.get_read_session() as session:
        state = session.get(AdminRemindState, guild_id)
        return state.last_reminded_at if state is not None else None


def set_last_reminded_at(guild_id: int, timestamp: datetime) -> None:
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        stmt = (
            sqlite_insert(AdminRemindState)
            .values(guild_id=guild_id, last_reminded_at=timestamp)
            .on_conflict_do_update(
                index_elements=[AdminRemindState.guild_id],
                set_={"last_reminded_at": timestamp},
            )
        )
        session.execute(stmt)
