from typing import List, Optional

from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, select

from internal import db


class Commendation(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", name="uq_commendation_guild_user"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    user_id: int = Field(index=True, nullable=False)
    amount: int = Field(default=0, nullable=False)


def get(guild_id: int, user_id: int) -> Optional["Commendation"]:
    """Return the Commendation for `(guild_id, user_id)`, or None."""
    with db.get_read_session() as session:
        sql = select(Commendation).where(
            Commendation.guild_id == guild_id,
            Commendation.user_id == user_id,
        )
        return session.exec(sql).first()


def create_or_update(
    guild_id: int,
    user_id: int,
    *,
    set_amount: Optional[int] = None,
    increment: int = 0,
) -> "Commendation":
    """Create a Commendation if missing, or update it.

    - If `set_amount` is provided it sets the absolute value.
    - Otherwise `increment` (can be negative) is added to the current amount.
    """
    with db.get_session() as session:
        if set_amount is not None:
            stmt = (
                sqlite_insert(Commendation)
                .values(guild_id=guild_id, user_id=user_id, amount=set_amount)
                .on_conflict_do_update(
                    index_elements=[Commendation.guild_id, Commendation.user_id],
                    set_={"amount": set_amount},
                )
            )
        else:
            insert_stmt = sqlite_insert(Commendation).values(
                guild_id=guild_id,
                user_id=user_id,
                amount=max(0, increment),
            )
            delta_expr = Commendation.amount + insert_stmt.excluded.amount if increment >= 0 else Commendation.amount + increment
            stmt = insert_stmt.on_conflict_do_update(
                index_elements=[Commendation.guild_id, Commendation.user_id],
                set_={"amount": delta_expr},
            )
        session.execute(stmt)
        sql = select(Commendation).where(
            Commendation.guild_id == guild_id,
            Commendation.user_id == user_id,
        )
        obj = session.exec(sql).first()
        assert obj is not None
        return obj


def list_all(guild_id: int) -> List["Commendation"]:
    """Return all Commendation rows for `guild_id`."""
    with db.get_read_session() as session:
        sql = select(Commendation).where(Commendation.guild_id == guild_id)
        return list(session.exec(sql).all())
