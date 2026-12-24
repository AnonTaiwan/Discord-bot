from datetime import datetime
from typing import Optional

import sqlalchemy as sa
from sqlmodel import Field, SQLModel, col

from internal import db


class WebSession(SQLModel, table=True):
    session_id_hash: str = Field(primary_key=True)
    user_id: int = Field(index=True, nullable=False)
    username: str = Field(nullable=False)
    global_name: Optional[str] = Field(default=None)
    avatar_hash: Optional[str] = Field(default=None)
    access_token_enc: str = Field(nullable=False)
    refresh_token_enc: Optional[str] = Field(default=None)
    token_expires_at: datetime = Field(nullable=False)
    created_at: datetime = Field(default_factory=db.utc_now_naive, nullable=False)
    expires_at: datetime = Field(index=True, nullable=False)


def create_session(
    *,
    session_id_hash: str,
    user_id: int,
    username: str,
    global_name: Optional[str],
    avatar_hash: Optional[str],
    access_token_enc: str,
    refresh_token_enc: Optional[str],
    token_expires_at: datetime,
    expires_at: datetime,
) -> WebSession:
    with db.get_session() as session:
        obj = WebSession(
            session_id_hash=session_id_hash,
            user_id=user_id,
            username=username,
            global_name=global_name,
            avatar_hash=avatar_hash,
            access_token_enc=access_token_enc,
            refresh_token_enc=refresh_token_enc,
            token_expires_at=token_expires_at,
            created_at=db.utc_now_naive(),
            expires_at=expires_at,
        )
        session.add(obj)
        return obj


def get_session_by_hash(session_id_hash: str) -> Optional[WebSession]:
    with db.get_read_session() as session:
        return session.get(WebSession, session_id_hash)


def update_session_tokens(
    session_id_hash: str,
    *,
    access_token_enc: str,
    refresh_token_enc: Optional[str],
    token_expires_at: datetime,
) -> Optional[WebSession]:
    with db.get_session() as session:
        obj = session.get(WebSession, session_id_hash)
        if obj is None:
            return None
        obj.access_token_enc = access_token_enc
        if refresh_token_enc is not None:
            obj.refresh_token_enc = refresh_token_enc
        obj.token_expires_at = token_expires_at
        return obj


def delete_session(session_id_hash: str) -> None:
    with db.get_session() as session:
        obj = session.get(WebSession, session_id_hash)
        if obj is not None:
            session.delete(obj)


def prune_expired_sessions(now: Optional[datetime] = None) -> int:
    cutoff = now or db.utc_now_naive()
    with db.get_session() as session:
        result = session.execute(sa.delete(WebSession).where(col(WebSession.expires_at) <= cutoff))
        return int(getattr(result, "rowcount", 0) or 0)
