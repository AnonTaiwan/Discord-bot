from collections.abc import Sequence
from datetime import datetime
from typing import Any, List, Optional

from sqlalchemy import Column, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Field, Session, SQLModel, col, select

from internal import db


class Guild(SQLModel, table=True):
    guild_id: int = Field(primary_key=True)
    name: str = Field(nullable=False)
    icon_hash: Optional[str] = Field(default=None)
    is_active: bool = Field(default=True, index=True)
    joined_at: datetime = Field(default_factory=db.utc_now_naive, nullable=False)
    updated_at: datetime = Field(default_factory=db.utc_now_naive, nullable=False)

    @classmethod
    def ensure_exists(cls, session: Session, guild_id: int, name: Optional[str] = None) -> None:
        """Atomically ensure a parent Guild row exists before FK-constrained writes."""
        now = db.utc_now_naive()
        stmt = (
            sqlite_insert(cls)
            .values(
                guild_id=guild_id,
                name=name or f"Guild {guild_id}",
                icon_hash=None,
                is_active=True,
                joined_at=now,
                updated_at=now,
            )
            .on_conflict_do_nothing(index_elements=[cls.guild_id])
        )
        session.execute(stmt)


class GuildCoreConfig(SQLModel, table=True):
    guild_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("guild.guild_id", ondelete="CASCADE"),
            primary_key=True,
        )
    )
    timezone: str = Field(default="Asia/Taipei", nullable=False)
    bot_playground_channel_id: Optional[int] = Field(default=None)
    admin_channel_id: Optional[int] = Field(default=None)
    channel_log_channel_id: Optional[int] = Field(default=None)
    worker_channel_id: Optional[int] = Field(default=None)
    offtopic_channel_id: Optional[int] = Field(default=None)
    test_channel_id: Optional[int] = Field(default=None)
    tts_channel_id: Optional[int] = Field(default=None)
    operator_role_ids_json: str = Field(default="[]", nullable=False)
    worker_role_ids_json: str = Field(default="[]", nullable=False)
    updated_at: datetime = Field(default_factory=db.utc_now_naive, nullable=False)
    updated_by: Optional[int] = Field(default=None)


class GuildModuleConfig(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("guild_id", "module_key", name="uq_guild_module"),)

    id: Optional[int] = Field(default=None, primary_key=True)
    guild_id: int = Field(
        sa_column=Column(
            Integer,
            ForeignKey("guild.guild_id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    module_key: str = Field(index=True, nullable=False)
    enabled: bool = Field(default=False, nullable=False)
    config_json: str = Field(default="{}", nullable=False)
    updated_at: datetime = Field(default_factory=db.utc_now_naive, nullable=False)
    updated_by: Optional[int] = Field(default=None)


def get_guild(guild_id: int) -> Optional[Guild]:
    with db.get_read_session() as session:
        return session.get(Guild, guild_id)


def list_guilds(active_only: bool = False) -> List[Guild]:
    with db.get_read_session() as session:
        sql = select(Guild)
        if active_only:
            sql = sql.where(Guild.is_active == True)  # noqa: E712
        return list(session.exec(sql).all())


def upsert_guild(
    guild_id: int,
    name: str,
    icon_hash: Optional[str] = None,
    is_active: bool = True,
) -> Guild:
    now = db.utc_now_naive()
    with db.get_session() as session:
        stmt = (
            sqlite_insert(Guild)
            .values(
                guild_id=guild_id,
                name=name,
                icon_hash=icon_hash,
                is_active=is_active,
                joined_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[Guild.guild_id],
                set_={
                    "name": name,
                    "icon_hash": icon_hash,
                    "is_active": is_active,
                    "updated_at": now,
                },
            )
        )
        session.execute(stmt)
        obj = session.get(Guild, guild_id)
        assert obj is not None
        return obj


def mark_guild_inactive(guild_id: int) -> None:
    now = db.utc_now_naive()
    with db.get_session() as session:
        obj = session.get(Guild, guild_id)
        if obj is not None:
            obj.is_active = False
            obj.updated_at = now


def get_core_config(guild_id: int) -> Optional[GuildCoreConfig]:
    with db.get_read_session() as session:
        return session.get(GuildCoreConfig, guild_id)


def upsert_core_config(
    guild_id: int,
    values: dict[str, Any],
    updated_by: Optional[int] = None,
) -> GuildCoreConfig:
    now = db.utc_now_naive()
    allowed_fields = {
        "timezone",
        "bot_playground_channel_id",
        "admin_channel_id",
        "channel_log_channel_id",
        "worker_channel_id",
        "offtopic_channel_id",
        "test_channel_id",
        "tts_channel_id",
        "operator_role_ids_json",
        "worker_role_ids_json",
    }
    filtered = {key: val for key, val in values.items() if key in allowed_fields}
    insert_values: dict[str, Any] = {
        "guild_id": guild_id,
        "timezone": "Asia/Taipei",
        "operator_role_ids_json": "[]",
        "worker_role_ids_json": "[]",
        "updated_at": now,
        "updated_by": updated_by,
        **filtered,
    }
    update_values: dict[str, Any] = {
        **filtered,
        "updated_at": now,
        "updated_by": updated_by,
    }
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        stmt = (
            sqlite_insert(GuildCoreConfig)
            .values(**insert_values)
            .on_conflict_do_update(
                index_elements=[GuildCoreConfig.guild_id],
                set_=update_values,
            )
        )
        session.execute(stmt)
        obj = session.get(GuildCoreConfig, guild_id)
        assert obj is not None
        return obj


def get_module_config(guild_id: int, module_key: str) -> Optional[GuildModuleConfig]:
    with db.get_read_session() as session:
        sql = select(GuildModuleConfig).where(
            GuildModuleConfig.guild_id == guild_id,
            GuildModuleConfig.module_key == module_key,
        )
        return session.exec(sql).first()


def list_module_configs(guild_id: int) -> List[GuildModuleConfig]:
    with db.get_read_session() as session:
        sql = select(GuildModuleConfig).where(GuildModuleConfig.guild_id == guild_id)
        return list(session.exec(sql).all())


def list_enabled_guild_ids(module_key: str) -> List[int]:
    with db.get_read_session() as session:
        sql = (
            select(GuildModuleConfig.guild_id)
            .join(Guild, Guild.guild_id == GuildModuleConfig.guild_id)
            .where(
                GuildModuleConfig.module_key == module_key,
                GuildModuleConfig.enabled == True,  # noqa: E712
                Guild.is_active == True,  # noqa: E712
            )
        )
        return list(session.exec(sql).all())


def count_enabled_modules_by_guild(
    guild_ids: Sequence[int],
    *,
    allowed_keys: Optional[Sequence[str]] = None,
) -> dict[int, int]:
    """Return `{guild_id: enabled_module_count}` using a single GROUP BY query (batched for SQLite bind limits)."""
    unique_ids: list[int] = list(dict.fromkeys(int(gid) for gid in guild_ids))
    if not unique_ids:
        return {}

    counts: dict[int, int] = {gid: 0 for gid in unique_ids}
    keys_list: Optional[list[str]] = None
    if allowed_keys is not None:
        keys_list = list(dict.fromkeys(allowed_keys))
        if not keys_list:
            return counts

    batch_size = 500
    with db.get_read_session() as session:
        for idx in range(0, len(unique_ids), batch_size):
            batch = unique_ids[idx : idx + batch_size]
            sql = (
                select(GuildModuleConfig.guild_id, func.count())
                .where(
                    col(GuildModuleConfig.guild_id).in_(batch),
                    GuildModuleConfig.enabled == True,  # noqa: E712
                )
                .group_by(GuildModuleConfig.guild_id)
            )
            if keys_list is not None:
                sql = sql.where(col(GuildModuleConfig.module_key).in_(keys_list))
            for gid, cnt in session.exec(sql).all():
                counts[int(gid)] = int(cnt)
    return counts


def bulk_set_modules_enabled(
    guild_id: int,
    module_keys: Sequence[str],
    enabled: bool,
    updated_by: Optional[int] = None,
) -> int:
    """Update only `enabled`, `updated_at`, and `updated_by` for multiple modules in one BEGIN IMMEDIATE transaction."""
    unique_keys = list(dict.fromkeys(module_keys))
    if not unique_keys:
        return 0

    now = db.utc_now_naive()
    flag = bool(enabled)
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        for key in unique_keys:
            stmt = (
                sqlite_insert(GuildModuleConfig)
                .values(
                    guild_id=guild_id,
                    module_key=key,
                    enabled=flag,
                    config_json="{}",
                    updated_at=now,
                    updated_by=updated_by,
                )
                .on_conflict_do_update(
                    index_elements=[GuildModuleConfig.guild_id, GuildModuleConfig.module_key],
                    set_={
                        "enabled": flag,
                        "updated_at": now,
                        "updated_by": updated_by,
                    },
                )
            )
            session.execute(stmt)
    return len(unique_keys)


def upsert_module_config(
    guild_id: int,
    module_key: str,
    enabled: bool,
    config_json: str,
    updated_by: Optional[int] = None,
) -> GuildModuleConfig:
    now = db.utc_now_naive()
    with db.get_session() as session:
        Guild.ensure_exists(session, guild_id)
        stmt = (
            sqlite_insert(GuildModuleConfig)
            .values(
                guild_id=guild_id,
                module_key=module_key,
                enabled=enabled,
                config_json=config_json,
                updated_at=now,
                updated_by=updated_by,
            )
            .on_conflict_do_update(
                index_elements=[GuildModuleConfig.guild_id, GuildModuleConfig.module_key],
                set_={
                    "enabled": enabled,
                    "config_json": config_json,
                    "updated_at": now,
                    "updated_by": updated_by,
                },
            )
        )
        session.execute(stmt)
        sql = select(GuildModuleConfig).where(
            GuildModuleConfig.guild_id == guild_id,
            GuildModuleConfig.module_key == module_key,
        )
        obj = session.exec(sql).first()
        assert obj is not None
        return obj
