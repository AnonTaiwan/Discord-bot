import re
from collections.abc import Iterable, Sequence
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from internal.guild_config import (
    MODULE_REGISTRY,
    GuildCoreConfigData,
    ModuleState,
    guild_config_mutation_lock,
)
from internal.module_schemas import BaseModuleConfig, RoutineManageConfig
from internal.security import (
    CHANNEL_PERM_MANAGE,
    CHANNEL_PERM_POST,
    CHANNEL_PERM_VIEW,
    CHANNEL_PERM_WEBHOOK_MANAGE,
    CHANNEL_PERM_WEBHOOK_POST,
    DiscordPermission,
)
from web.deps import GuildAdminContext
from web.schemas import DiscordUserDTO, GuildCoreConfigDTO, ModuleStatusDTO

try:
    import discord as _discord
except ImportError:  # pragma: no cover - fallback when py-cord is unavailable in minimal test envs
    _discord = None  # type: ignore[assignment]

_CUSTOM_EMOJI_RE = re.compile(r"^<a?:[A-Za-z0-9_]+:(\d+)>$")

# Backup / recording sink fields whose redirection is restricted to guild Administrators.
SINK_CHANNEL_ADMIN_FIELDS: dict[str, str] = {
    "manage": "log_channel_id",
    "log": "channel_log_channel_id",
    "record": "output_channel_id",
}

__all__ = ["guild_config_mutation_lock"]


def is_unique_violation(exc: IntegrityError, constraint_name: str, table_columns: str) -> bool:
    msg = str(getattr(exc, "orig", exc)).lower()
    if constraint_name.lower() in msg:
        return True
    return "unique constraint failed" in msg and table_columns.lower() in msg


def format_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.isoformat().replace("+00:00", "Z")


def resolve_discord_user(
    guild: Any,
    bot: Any,
    user_id: int,
    *,
    allow_global_lookup: bool = False,
) -> DiscordUserDTO:
    """Resolve a Discord user ID from in-memory guild/bot caches (zero network I/O)."""
    member = guild.get_member(user_id) if guild is not None and hasattr(guild, "get_member") else None
    if member is not None:
        avatar = getattr(member, "display_avatar", None)
        return DiscordUserDTO(
            id=user_id,
            username=getattr(member, "name", None),
            display_name=getattr(member, "display_name", None) or getattr(member, "name", None),
            avatar_url=str(avatar.url) if avatar is not None else None,
            in_guild=True,
        )
    if allow_global_lookup:
        user = bot.get_user(user_id) if bot is not None and hasattr(bot, "get_user") else None
        if user is not None:
            avatar = getattr(user, "display_avatar", None)
            return DiscordUserDTO(
                id=user_id,
                username=getattr(user, "name", None),
                display_name=getattr(user, "display_name", None) or getattr(user, "name", None),
                avatar_url=str(avatar.url) if avatar is not None else None,
                in_guild=False,
            )
    return DiscordUserDTO(id=user_id, in_guild=False)


def to_core_dto(core: GuildCoreConfigData) -> GuildCoreConfigDTO:
    return GuildCoreConfigDTO(
        guild_id=core.guild_id,
        timezone=core.timezone or "Asia/Taipei",
        bot_playground_channel_id=core.bot_playground_channel_id,
        admin_channel_id=core.admin_channel_id,
        channel_log_channel_id=core.channel_log_channel_id,
        worker_channel_id=core.worker_channel_id,
        offtopic_channel_id=core.offtopic_channel_id,
        test_channel_id=core.test_channel_id,
        tts_channel_id=core.tts_channel_id,
        operator_role_ids=list(core.operator_role_ids),
        worker_role_ids=list(core.worker_role_ids),
        updated_at=format_utc_iso(core.updated_at),
        updated_by=core.updated_by,
    )


def to_module_dto(module_key: str, state: ModuleState) -> ModuleStatusDTO:
    defn = MODULE_REGISTRY[module_key]
    return ModuleStatusDTO(
        module_key=defn.key,
        display_name=defn.display_name,
        description=defn.description,
        category=defn.category,
        is_global_dev_only=defn.is_global_dev_only,
        enabled=state.enabled,
        config=state.config.model_dump(mode="json"),
        updated_at=format_utc_iso(state.updated_at),
        updated_by=state.updated_by,
    )


def visible_module_dtos(states: dict[str, ModuleState], is_developer: bool) -> list[ModuleStatusDTO]:
    items: list[ModuleStatusDTO] = []
    for key, defn in MODULE_REGISTRY.items():
        if defn.is_global_dev_only and not is_developer:
            continue
        state = states.get(key)
        if state is not None:
            items.append(to_module_dto(key, state))
    return items


def count_enabled_per_guild_modules(states: dict[str, ModuleState]) -> tuple[int, int]:
    enabled_count = 0
    total_count = 0
    for key, defn in MODULE_REGISTRY.items():
        if defn.is_global_dev_only:
            continue
        total_count += 1
        state = states.get(key)
        if state is not None and state.enabled:
            enabled_count += 1
    return enabled_count, total_count


def is_guild_administrator(ctx: GuildAdminContext) -> bool:
    """Return True if caller is a global developer, guild owner, or has Discord Administrator."""
    if ctx.user.is_developer:
        return True
    if getattr(ctx.guild, "owner_id", None) == ctx.user.user_id:
        return True
    member = ctx.member
    if member is None:
        return False
    perms = getattr(member, "guild_permissions", None)
    return bool(getattr(perms, "administrator", False))


def _is_allowed_channel_type(guild: Any, channel: Any, *, allow_voice: bool = False) -> bool:
    if _discord is not None and isinstance(channel, _discord.abc.GuildChannel):
        if allow_voice:
            return isinstance(channel, (_discord.TextChannel, _discord.VoiceChannel))
        return isinstance(channel, _discord.TextChannel)
    text_channels = getattr(guild, "text_channels", None)
    voice_channels = getattr(guild, "voice_channels", None)
    if text_channels is not None or voice_channels is not None:
        allowed_ids = {c.id for c in (text_channels or ())}
        if allow_voice:
            allowed_ids.update(c.id for c in (voice_channels or ()))
        return getattr(channel, "id", None) in allowed_ids
    return True


def assert_channels_belong_to_guild(
    guild: Any,
    channel_ids: list[Optional[int]],
    *,
    allow_voice: bool = False,
) -> None:
    for cid in channel_ids:
        if cid is None:
            continue
        channel = guild.get_channel(cid)
        if channel is None:
            raise HTTPException(
                status_code=422,
                detail=f"頻道 ID {cid} 不屬於此伺服器或不存在",
            )
        if not _is_allowed_channel_type(guild, channel, allow_voice=allow_voice):
            expected_kind = "文字或語音頻道" if allow_voice else "文字頻道"
            raise HTTPException(
                status_code=422,
                detail=f"頻道 ID {cid} 不是有效的{expected_kind}",
            )


def assert_actor_channel_permissions(
    ctx: GuildAdminContext,
    channel_ids: Iterable[Optional[int]],
    required_perms: Sequence[DiscordPermission],
    *,
    action_label: str,
) -> None:
    """Enforce per-channel Discord permissions for non-developer / non-Administrator callers."""
    if is_guild_administrator(ctx):
        return
    if ctx.member is None:
        raise HTTPException(status_code=403, detail="無法驗證您在此伺服器的頻道權限")

    for cid in channel_ids:
        if cid is None:
            continue
        channel = ctx.guild.get_channel(cid)
        if channel is None:
            raise HTTPException(
                status_code=422,
                detail=f"頻道 ID {cid} 不屬於此伺服器或不存在",
            )
        perms = channel.permissions_for(ctx.member)
        if any(not bool(getattr(perms, perm_name, False)) for perm_name in required_perms):
            raise HTTPException(
                status_code=403,
                detail=f"您沒有在頻道 ID {cid} {action_label}的權限",
            )


def assert_roles_belong_to_guild(guild: Any, role_ids: list[Optional[int]]) -> None:
    for rid in role_ids:
        if rid is None:
            continue
        if guild.get_role(rid) is None:
            raise HTTPException(
                status_code=422,
                detail=f"身分組 ID {rid} 不屬於此伺服器或不存在",
            )


def assert_stickers_belong_to_guild(guild: Any, sticker_ids: list[int]) -> None:
    if not sticker_ids:
        return
    valid_ids = {s.id for s in getattr(guild, "stickers", [])}
    for sid in sticker_ids:
        if sid not in valid_ids:
            raise HTTPException(
                status_code=422,
                detail=f"貼圖 ID {sid} 不屬於此伺服器或不存在",
            )


def assert_emojis_belong_to_guild(guild: Any, emoji_values: list[str]) -> None:
    valid_ids = {e.id for e in getattr(guild, "emojis", [])}
    for val in emoji_values:
        match = _CUSTOM_EMOJI_RE.fullmatch(val.strip())
        if match:
            emoji_id = int(match.group(1))
            if emoji_id not in valid_ids:
                raise HTTPException(
                    status_code=422,
                    detail=f"自訂表情符號 ID {emoji_id} 不屬於此伺服器或不存在",
                )


def validate_module_guild_ownership(
    validated: BaseModuleConfig,
    guild: Any,
    *,
    module_key: Optional[str] = None,
) -> None:
    """Validate that all Discord resources referenced by a module config belong to `guild`."""
    refs = validated.referenced_resources()
    allow_voice = module_key == "routine_manage" or isinstance(validated, RoutineManageConfig)
    assert_channels_belong_to_guild(guild, list(refs.channel_ids), allow_voice=allow_voice)
    assert_roles_belong_to_guild(guild, list(refs.role_ids))
    assert_stickers_belong_to_guild(guild, refs.sticker_ids)
    assert_emojis_belong_to_guild(guild, refs.emoji_values)


def validate_module_actor_permissions(
    ctx: GuildAdminContext,
    module_key: str,
    validated: BaseModuleConfig,
    existing_config: BaseModuleConfig,
    *,
    check_channel_perms: bool = True,
    core_config: Optional[GuildCoreConfigData] = None,
) -> None:
    """Enforce channel-level permissions and sink-channel admin restrictions for Manage Guild callers."""
    if is_guild_administrator(ctx):
        return

    # Backup / recording sink redirection is restricted to guild Administrators
    sink_field = SINK_CHANNEL_ADMIN_FIELDS.get(module_key)
    if sink_field is not None:
        if getattr(validated, sink_field, None) != getattr(existing_config, sink_field, None):
            raise HTTPException(
                status_code=403,
                detail="僅限伺服器管理員（Administrator）修改紀錄備份或錄音輸出頻道設定",
            )

    if not check_channel_perms:
        return

    if core_config is None:
        raise ValueError("core_config is required when check_channel_perms is True")

    if module_key == "routine_manage":
        countdown_cids = [item.channel_id for item in getattr(validated, "countdowns", [])]
        assert_actor_channel_permissions(
            ctx,
            countdown_cids,
            CHANNEL_PERM_MANAGE,
            action_label="檢視與管理頻道",
        )
    elif module_key == "routine_message":
        greeting_cid = getattr(validated, "greeting_channel_id", None)
        if greeting_cid is None and getattr(validated, "greeting_enabled", False):
            greeting_cid = core_config.offtopic_channel_id
        target_cids: list[Optional[int]] = [greeting_cid]
        target_cids.extend(item.channel_id for item in getattr(validated, "custom_routines", []))
        assert_actor_channel_permissions(
            ctx,
            target_cids,
            CHANNEL_PERM_POST,
            action_label="檢視頻道與傳送訊息",
        )
    elif module_key == "health":
        health_cid = getattr(validated, "channel_id", None)
        if health_cid is None:
            health_cid = core_config.test_channel_id
        assert_actor_channel_permissions(
            ctx,
            [health_cid],
            CHANNEL_PERM_POST,
            action_label="檢視頻道與傳送訊息",
        )
    elif module_key == "omikuji":
        reset_cid = getattr(validated, "daily_reset_channel_id", None)
        if reset_cid is None:
            reset_cid = core_config.bot_playground_channel_id
        omikuji_cids: list[Optional[int]] = [reset_cid]
        omikuji_cids.extend(getattr(validated, "allowed_channel_ids", []))
        assert_actor_channel_permissions(
            ctx,
            omikuji_cids,
            CHANNEL_PERM_POST,
            action_label="檢視頻道與傳送訊息",
        )
    elif module_key == "auto_reply":
        webhook_cids = [item.channel_id for item in getattr(validated, "webhook_replies", [])]
        assert_actor_channel_permissions(
            ctx,
            webhook_cids,
            CHANNEL_PERM_WEBHOOK_POST,
            action_label="檢視頻道、傳送訊息與管理 Webhook",
        )
        ignored_cids = list(getattr(validated, "ignored_channel_ids", []))
        assert_actor_channel_permissions(
            ctx,
            ignored_cids,
            CHANNEL_PERM_VIEW,
            action_label="檢視頻道",
        )
    elif module_key == "enrich":
        enrich_cids: list[Optional[int]] = list(getattr(validated, "allowed_channel_ids", []))
        remind_cid = getattr(validated, "online_remind_channel_id", None)
        if remind_cid is None:
            remind_cid = core_config.offtopic_channel_id
        if remind_cid is not None:
            enrich_cids.append(remind_cid)
        assert_actor_channel_permissions(
            ctx,
            enrich_cids,
            CHANNEL_PERM_WEBHOOK_POST,
            action_label="檢視頻道、傳送訊息與管理 Webhook",
        )
    elif module_key == "admin_remind":
        admin_cid = getattr(validated, "channel_id", None)
        if admin_cid is None:
            admin_cid = core_config.admin_channel_id
        assert_actor_channel_permissions(
            ctx,
            [admin_cid],
            CHANNEL_PERM_WEBHOOK_MANAGE,
            action_label="檢視頻道與管理 Webhook",
        )
    elif module_key in {"voice", "trace_link_warning", "gacha"}:
        refs = validated.referenced_resources()
        assert_actor_channel_permissions(
            ctx,
            refs.channel_ids,
            CHANNEL_PERM_VIEW,
            action_label="檢視頻道",
        )
