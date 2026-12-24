from datetime import datetime
from typing import List, Optional

import sqlalchemy as sa
from sqlmodel import Field, SQLModel, col, select

from internal import db


class KickReservationLimitError(ValueError):
    """Raised when a user exceeds the per-guild active kick reservation limit."""


class KickReservation(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    user_id: int = Field(index=True)
    reservation_time: datetime = Field(index=True)


def list_all_kick_reservations(guild_id: Optional[int] = None) -> List[KickReservation]:
    with db.get_read_session() as session:
        sql = select(KickReservation)
        if guild_id is not None:
            sql = sql.where(KickReservation.guild_id == guild_id)
        return list(session.exec(sql).all())


def list_kick_reservations_by_user(guild_id: int, user_id: int) -> List[KickReservation]:
    with db.get_read_session() as session:
        sql = select(KickReservation).where(
            KickReservation.guild_id == guild_id,
            KickReservation.user_id == user_id,
        )
        return list(session.exec(sql).all())


def add_kick_reservation(
    guild_id: int,
    user_id: int,
    reservation_time: datetime,
    *,
    max_per_user: Optional[int] = None,
) -> KickReservation:
    with db.get_session() as session:
        if max_per_user is not None:
            count = session.exec(
                select(sa.func.count())
                .select_from(KickReservation)
                .where(
                    KickReservation.guild_id == guild_id,
                    KickReservation.user_id == user_id,
                )
            ).one()
            if int(count) >= max_per_user:
                raise KickReservationLimitError(f"每位成員最多同時保留 {max_per_user} 筆語音預約踢出紀錄")
        obj = KickReservation(
            guild_id=guild_id,
            user_id=user_id,
            reservation_time=reservation_time,
        )
        session.add(obj)
        return obj


def get_due_kick_reservations(before: datetime) -> List[KickReservation]:
    with db.get_read_session() as session:
        sql = select(KickReservation).where(KickReservation.reservation_time <= before)
        return list(session.exec(sql).all())


def claim_kick_reservation_by_id(reservation_id: int) -> Optional[KickReservation]:
    """Atomically look up and delete a kick reservation under BEGIN IMMEDIATE."""
    with db.get_session() as session:
        obj = session.get(KickReservation, reservation_id)
        if obj is None:
            return None
        claimed = KickReservation(
            id=obj.id,
            guild_id=obj.guild_id,
            user_id=obj.user_id,
            reservation_time=obj.reservation_time,
        )
        session.delete(obj)
        return claimed


def remove_kick_reservation_by_id(_id: int) -> None:
    with db.get_session() as session:
        obj = session.get(KickReservation, _id)
        if obj:
            session.delete(obj)


def remove_kick_reservation_by_user(guild_id: int, user_id: int) -> int:
    with db.get_session() as session:
        result = session.execute(
            sa.delete(KickReservation).where(
                col(KickReservation.guild_id) == guild_id,
                col(KickReservation.user_id) == user_id,
            )
        )
        return int(getattr(result, "rowcount", 0) or 0)
