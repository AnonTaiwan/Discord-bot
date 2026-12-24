from typing import List, Optional

from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, select

from internal import db


class Lotto(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", name="uq_lotto_guild_user"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    user_id: int = Field(index=True, nullable=False)


def list_pool(guild_id: int) -> List[int]:
    with db.get_read_session() as session:
        sql = select(Lotto).where(Lotto.guild_id == guild_id)
        return [o.user_id for o in session.exec(sql).all()]


def has_user(guild_id: int, user_id: int) -> bool:
    with db.get_read_session() as session:
        sql = select(Lotto).where(Lotto.guild_id == guild_id, Lotto.user_id == user_id)
        return session.exec(sql).first() is not None


def add_user(guild_id: int, user_id: int) -> bool:
    with db.get_session() as session:
        stmt = (
            sqlite_insert(Lotto)
            .values(guild_id=guild_id, user_id=user_id)
            .on_conflict_do_nothing(index_elements=[Lotto.guild_id, Lotto.user_id])
        )
        res = session.execute(stmt)
        return bool(res.rowcount and res.rowcount > 0)


def remove_user(guild_id: int, user_id: int) -> bool:
    with db.get_session() as session:
        sql = select(Lotto).where(Lotto.guild_id == guild_id, Lotto.user_id == user_id)
        objs = list(session.exec(sql).all())
        if not objs:
            return False
        for o in objs:
            session.delete(o)
        return True
