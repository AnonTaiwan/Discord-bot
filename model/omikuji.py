from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

import sqlalchemy as sa
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, select

from internal import db

_DEFAULT_TZ = timezone(timedelta(hours=8))


class OmikujiDraw(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", "draw_date", name="uq_omikuji_guild_user_date"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    user_id: int = Field(index=True, nullable=False)
    draw_date: date = Field(index=True)
    result: Optional[str] = Field(default=None, index=False)

    @classmethod
    def try_claim_draw(
        cls,
        guild_id: int,
        user_id: int,
        draw_date: Optional[date] = None,
        result: Optional[str] = None,
    ) -> bool:
        """Atomically claim a daily draw slot; returns True if inserted, False if already drawn."""
        if draw_date is None:
            draw_date = _today()
        with db.get_session() as session:
            stmt = (
                sqlite_insert(cls)
                .values(guild_id=guild_id, user_id=user_id, draw_date=draw_date, result=result)
                .on_conflict_do_nothing(index_elements=[cls.guild_id, cls.user_id, cls.draw_date])
            )
            res = session.execute(stmt)
            return bool(res.rowcount and res.rowcount > 0)


def try_claim_draw(
    guild_id: int,
    user_id: int,
    draw_date: Optional[date] = None,
    result: Optional[str] = None,
) -> bool:
    return OmikujiDraw.try_claim_draw(guild_id, user_id, draw_date=draw_date, result=result)


def _today() -> date:
    return datetime.now(_DEFAULT_TZ).date()


def has_drawn(guild_id: int, user_id: int, draw_date: Optional[date] = None) -> bool:
    if draw_date is None:
        draw_date = _today()
    with db.get_read_session() as session:
        sql = select(OmikujiDraw).where(
            OmikujiDraw.guild_id == guild_id,
            OmikujiDraw.user_id == user_id,
            OmikujiDraw.draw_date == draw_date,
        )
        return session.exec(sql).first() is not None


def record_draw(
    guild_id: int,
    user_id: int,
    draw_date: Optional[date] = None,
    result: Optional[str] = None,
) -> OmikujiDraw:
    if draw_date is None:
        draw_date = _today()
    with db.get_session() as session:
        insert_stmt = sqlite_insert(OmikujiDraw).values(
            guild_id=guild_id,
            user_id=user_id,
            draw_date=draw_date,
            result=result,
        )
        if result is not None:
            stmt = insert_stmt.on_conflict_do_update(
                index_elements=[OmikujiDraw.guild_id, OmikujiDraw.user_id, OmikujiDraw.draw_date],
                set_={"result": result},
            )
        else:
            stmt = insert_stmt.on_conflict_do_nothing(
                index_elements=[OmikujiDraw.guild_id, OmikujiDraw.user_id, OmikujiDraw.draw_date],
            )
        session.execute(stmt)
        sql = select(OmikujiDraw).where(
            OmikujiDraw.guild_id == guild_id,
            OmikujiDraw.user_id == user_id,
            OmikujiDraw.draw_date == draw_date,
        )
        obj = session.exec(sql).first()
        assert obj is not None
        return obj


def reset_user(guild_id: int, user_id: int, draw_date: Optional[date] = None) -> None:
    if draw_date is None:
        draw_date = _today()
    with db.get_session() as session:
        session.execute(
            sa.delete(OmikujiDraw).where(
                OmikujiDraw.guild_id == guild_id,
                OmikujiDraw.user_id == user_id,
                OmikujiDraw.draw_date == draw_date,
            )
        )


def reset_all(guild_id: int, draw_date: Optional[date] = None) -> None:
    if draw_date is None:
        draw_date = _today()
    with db.get_session() as session:
        session.execute(
            sa.delete(OmikujiDraw).where(
                OmikujiDraw.guild_id == guild_id,
                OmikujiDraw.draw_date == draw_date,
            )
        )


def list_all(guild_id: int, draw_date: Optional[date] = None) -> List[int]:
    if draw_date is None:
        draw_date = _today()
    with db.get_read_session() as session:
        sql = select(OmikujiDraw).where(
            OmikujiDraw.guild_id == guild_id,
            OmikujiDraw.draw_date == draw_date,
        )
        return [o.user_id for o in session.exec(sql).all()]


def recent_draws(
    guild_id: int,
    user_id: int,
    days: int = 5,
    today: Optional[date] = None,
) -> List[OmikujiDraw]:
    """Return draws for the user in `guild_id` from the last `days` days (including today), newest first."""
    if days <= 0:
        return []
    ref_day = today or _today()
    since = ref_day - timedelta(days=days - 1)
    with db.get_read_session() as session:
        sql = select(OmikujiDraw).where(
            OmikujiDraw.guild_id == guild_id,
            OmikujiDraw.user_id == user_id,
            OmikujiDraw.draw_date >= since,
            OmikujiDraw.result.is_not(None),  # type: ignore[union-attr]
        )
        rows = list(session.exec(sql).all())
        rows.sort(key=lambda o: o.draw_date or date.min, reverse=True)
        return rows
