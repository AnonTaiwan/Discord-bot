import json
from typing import Any, List, Optional, Tuple

import sqlalchemy as sa
from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, SQLModel, col, select

from internal import db
from internal.security import decrypt_webhook_token, encrypt_webhook_token
from model.guild import Guild

MAX_ENRICH_PROFILES_PER_GUILD = 100


class EnrichProfileLimitError(ValueError):
    """Raised when creating an EnrichProfile would exceed MAX_ENRICH_PROFILES_PER_GUILD."""


class EnrichProfile(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "user_id", name="uq_enrichprofile_guild_user"),)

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
    gender: str = Field(default="Male", nullable=False)
    status: bool = Field(default=True, nullable=False)
    online_remind: bool = Field(default=False, nullable=False)


class EnrichPersona(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("profile_id", "name", name="uq_enrichpersona_profile_name"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    profile_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("enrichprofile.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    guild_id: int = Field(index=True, nullable=False)
    name: str = Field(nullable=False)
    avatar_b64: Optional[str] = Field(default=None)
    custom_messages_json: str = Field(default="[]", nullable=False)


class EnrichWebhook(SQLModel, table=True):
    __table_args__ = (
        UniqueConstraint(
            "guild_id",
            "user_id",
            "channel_id",
            "persona_name",
            name="uq_enrichwebhook_guild_user_channel_persona",
        ),
    )

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("guild.guild_id", ondelete="CASCADE", name="fk_enrichwebhook_guild_id"),
            nullable=False,
            index=True,
        )
    )
    user_id: int = Field(index=True, nullable=False)
    channel_id: int = Field(index=True, nullable=False)
    persona_name: str = Field(nullable=False)
    webhook_id: int = Field(nullable=False)
    webhook_token: str = Field(nullable=False)


def _serialize_messages(messages: Any) -> str:
    if isinstance(messages, str):
        return messages
    return json.dumps(list(messages or []), ensure_ascii=False)


def count_profiles(guild_id: int) -> int:
    with db.get_read_session() as session:
        count = session.exec(select(sa.func.count()).select_from(EnrichProfile).where(EnrichProfile.guild_id == guild_id)).one()
        return int(count)


def list_profiles(guild_id: int) -> List[Tuple[EnrichProfile, List[EnrichPersona]]]:
    with db.get_read_session() as session:
        profiles = list(session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id)).all())
        if not profiles:
            return []
        personas = list(session.exec(select(EnrichPersona).where(EnrichPersona.guild_id == guild_id)).all())
        by_profile: dict[int, List[EnrichPersona]] = {}
        for persona in personas:
            by_profile.setdefault(persona.profile_id, []).append(persona)
        return [(p, by_profile.get(p.id, [])) for p in profiles if p.id is not None]


def get_profile_by_user(guild_id: int, user_id: int) -> Optional[Tuple[EnrichProfile, List[EnrichPersona]]]:
    with db.get_read_session() as session:
        profile = session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id, EnrichProfile.user_id == user_id)).first()
        if profile is None or profile.id is None:
            return None
        personas = list(session.exec(select(EnrichPersona).where(EnrichPersona.profile_id == profile.id)).all())
        return profile, personas


def get_profile_by_id(guild_id: int, profile_id: int) -> Optional[Tuple[EnrichProfile, List[EnrichPersona]]]:
    with db.get_read_session() as session:
        profile = session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id, EnrichProfile.id == profile_id)).first()
        if profile is None or profile.id is None:
            return None
        personas = list(session.exec(select(EnrichPersona).where(EnrichPersona.profile_id == profile.id)).all())
        return profile, personas


def create_profile(
    guild_id: int,
    user_id: int,
    gender: str = "Male",
    status: bool = True,
    online_remind: bool = False,
    personas: Optional[List[dict[str, Any]]] = None,
) -> Tuple[EnrichProfile, List[EnrichPersona]]:
    with db.get_session() as session:
        current_count = session.exec(select(sa.func.count()).select_from(EnrichProfile).where(EnrichProfile.guild_id == guild_id)).one()
        if int(current_count) >= MAX_ENRICH_PROFILES_PER_GUILD:
            raise EnrichProfileLimitError(f"每個伺服器最多只能建立 {MAX_ENRICH_PROFILES_PER_GUILD} 筆 Enrich 設定檔")

        Guild.ensure_exists(session, guild_id)
        profile = EnrichProfile(
            guild_id=guild_id,
            user_id=user_id,
            gender=gender,
            status=status,
            online_remind=online_remind,
        )
        session.add(profile)
        session.flush()
        created_personas: List[EnrichPersona] = []
        for item in personas or []:
            persona = EnrichPersona(
                profile_id=profile.id,  # type: ignore[arg-type]
                guild_id=guild_id,
                name=item["name"],
                avatar_b64=item.get("avatar_b64"),
                custom_messages_json=_serialize_messages(item.get("custom_messages", [])),
            )
            session.add(persona)
            created_personas.append(persona)
        session.flush()
        return profile, created_personas


def update_profile(
    guild_id: int,
    profile_id: int,
    *,
    gender: Optional[str] = None,
    status: Optional[bool] = None,
    online_remind: Optional[bool] = None,
    personas: Optional[List[dict[str, Any]]] = None,
) -> Optional[Tuple[EnrichProfile, List[EnrichPersona]]]:
    with db.get_session() as session:
        profile = session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id, EnrichProfile.id == profile_id)).first()
        if profile is None or profile.id is None:
            return None

        if gender is not None:
            profile.gender = gender
        if status is not None:
            profile.status = status
        if online_remind is not None:
            profile.online_remind = online_remind

        if personas is not None:
            existing_personas = list(session.exec(select(EnrichPersona).where(EnrichPersona.profile_id == profile.id)).all())
            old_avatars_by_name: dict[str, set[Optional[str]]] = {}
            for existing in existing_personas:
                old_avatars_by_name.setdefault(existing.name, set()).add(existing.avatar_b64)

            session.execute(sa.delete(EnrichPersona).where(EnrichPersona.profile_id == profile.id))
            session.flush()
            new_personas: List[EnrichPersona] = []
            new_names: set[str] = set()
            avatar_changed_names: set[str] = set()
            for item in personas:
                persona_name = item["name"]
                new_avatar_b64 = item.get("avatar_b64")
                new_names.add(persona_name)
                if persona_name in old_avatars_by_name and old_avatars_by_name[persona_name] != {new_avatar_b64}:
                    avatar_changed_names.add(persona_name)
                persona = EnrichPersona(
                    profile_id=profile.id,
                    guild_id=guild_id,
                    name=persona_name,
                    avatar_b64=new_avatar_b64,
                    custom_messages_json=_serialize_messages(item.get("custom_messages", [])),
                )
                session.add(persona)
                new_personas.append(persona)
            # Remove orphaned EnrichWebhook rows for renamed/deleted personas and stale avatars
            keep_names = new_names - avatar_changed_names
            if keep_names:
                session.execute(
                    sa.delete(EnrichWebhook).where(
                        EnrichWebhook.guild_id == guild_id,
                        EnrichWebhook.user_id == profile.user_id,
                        col(EnrichWebhook.persona_name).not_in(keep_names),
                    )
                )
            else:
                session.execute(
                    sa.delete(EnrichWebhook).where(
                        EnrichWebhook.guild_id == guild_id,
                        EnrichWebhook.user_id == profile.user_id,
                    )
                )
            session.flush()
            return profile, new_personas

        current_personas = list(session.exec(select(EnrichPersona).where(EnrichPersona.profile_id == profile.id)).all())
        return profile, current_personas


def update_profile_flags(
    guild_id: int,
    user_id: int,
    *,
    status: Optional[bool] = None,
    online_remind: Optional[bool] = None,
) -> Optional[EnrichProfile]:
    with db.get_session() as session:
        profile = session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id, EnrichProfile.user_id == user_id)).first()
        if profile is None:
            return None
        if status is not None:
            profile.status = status
        if online_remind is not None:
            profile.online_remind = online_remind
        return profile


def delete_profile(guild_id: int, profile_id: int) -> bool:
    with db.get_session() as session:
        profile = session.exec(select(EnrichProfile).where(EnrichProfile.guild_id == guild_id, EnrichProfile.id == profile_id)).first()
        if profile is None:
            return False
        session.execute(
            sa.delete(EnrichWebhook).where(
                EnrichWebhook.guild_id == guild_id,
                EnrichWebhook.user_id == profile.user_id,
            )
        )
        session.delete(profile)
        return True


def get_webhook(guild_id: int, user_id: int, channel_id: int, persona_name: str) -> Optional[EnrichWebhook]:
    with db.get_read_session() as session:
        obj = session.exec(
            select(EnrichWebhook).where(
                EnrichWebhook.guild_id == guild_id,
                EnrichWebhook.user_id == user_id,
                EnrichWebhook.channel_id == channel_id,
                EnrichWebhook.persona_name == persona_name,
            )
        ).first()
    if obj is not None:
        obj.webhook_token = decrypt_webhook_token(obj.webhook_token)
    return obj


def upsert_webhook(
    guild_id: int,
    user_id: int,
    channel_id: int,
    persona_name: str,
    webhook_id: int,
    webhook_token: str,
) -> EnrichWebhook:
    stored_token = encrypt_webhook_token(webhook_token)
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        stmt = (
            sqlite_insert(EnrichWebhook)
            .values(
                guild_id=guild_id,
                user_id=user_id,
                channel_id=channel_id,
                persona_name=persona_name,
                webhook_id=webhook_id,
                webhook_token=stored_token,
            )
            .on_conflict_do_update(
                index_elements=[
                    EnrichWebhook.guild_id,
                    EnrichWebhook.user_id,
                    EnrichWebhook.channel_id,
                    EnrichWebhook.persona_name,
                ],
                set_={
                    "webhook_id": webhook_id,
                    "webhook_token": stored_token,
                },
            )
        )
        session.execute(stmt)
        obj = session.exec(
            select(EnrichWebhook).where(
                EnrichWebhook.guild_id == guild_id,
                EnrichWebhook.user_id == user_id,
                EnrichWebhook.channel_id == channel_id,
                EnrichWebhook.persona_name == persona_name,
            )
        ).first()
        assert obj is not None
    obj.webhook_token = webhook_token
    return obj


def delete_webhook(guild_id: int, user_id: int, channel_id: int, persona_name: str) -> None:
    with db.get_session() as session:
        obj = session.exec(
            select(EnrichWebhook).where(
                EnrichWebhook.guild_id == guild_id,
                EnrichWebhook.user_id == user_id,
                EnrichWebhook.channel_id == channel_id,
                EnrichWebhook.persona_name == persona_name,
            )
        ).first()
        if obj is not None:
            session.delete(obj)
