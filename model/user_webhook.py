from typing import Optional

from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, UniqueConstraint, select

from internal import db
from internal.security import decrypt_webhook_token, encrypt_webhook_token


class UserWebhookData(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", "channel_id", name="uq_userwebhook_guild_user_channel"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(index=True, nullable=False)
    user_id: int = Field(nullable=False)
    channel_id: int = Field(nullable=False)
    webhook_id: int = Field(nullable=False)
    webhook_token: str = Field(nullable=False)
    name: str = Field(default="", nullable=False)
    icon: bytes = Field(default=b"", nullable=False)


def get_webhook_data(guild_id: int, user_id: int, channel_id: int) -> Optional[UserWebhookData]:
    with db.get_read_session() as session:
        obj = session.exec(
            select(UserWebhookData).where(
                UserWebhookData.guild_id == guild_id,
                UserWebhookData.user_id == user_id,
                UserWebhookData.channel_id == channel_id,
            )
        ).first()
    if obj is not None:
        obj.webhook_token = decrypt_webhook_token(obj.webhook_token)
    return obj


def update_user_webhook(
    guild_id: int,
    user_id: int,
    channel_id: int,
    webhook_id: int,
    webhook_token: str,
    name: str = "",
    icon: bytes = b"",
) -> UserWebhookData:
    stored_token = encrypt_webhook_token(webhook_token)
    with db.get_session() as session:
        stmt = (
            sqlite_insert(UserWebhookData)
            .values(
                guild_id=guild_id,
                user_id=user_id,
                channel_id=channel_id,
                webhook_id=webhook_id,
                webhook_token=stored_token,
                name=name,
                icon=icon,
            )
            .on_conflict_do_update(
                index_elements=[
                    UserWebhookData.guild_id,
                    UserWebhookData.user_id,
                    UserWebhookData.channel_id,
                ],
                set_={
                    "webhook_id": webhook_id,
                    "webhook_token": stored_token,
                    "name": name,
                    "icon": icon,
                },
            )
        )
        session.execute(stmt)
        user_webhook_data = session.exec(
            select(UserWebhookData).where(
                UserWebhookData.guild_id == guild_id,
                UserWebhookData.user_id == user_id,
                UserWebhookData.channel_id == channel_id,
            )
        ).first()
        assert user_webhook_data is not None
    user_webhook_data.webhook_token = webhook_token
    return user_webhook_data
