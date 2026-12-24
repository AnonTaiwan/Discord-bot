import asyncio
import math
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request

from internal.guild_config import GuildCoreConfigData, ModuleState
from internal.module_schemas import OMIKUJI_STATIC_DIR, STATIC_DIR
from internal.rate_limit import SlidingWindowRateLimiter
from internal.security import (
    ALLOWED_STATIC_IMAGE_EXTENSIONS,
    CHANNEL_PERM_POST,
    CHANNEL_PERM_WEBHOOK_MANAGE,
    CHANNEL_PERM_WEBHOOK_POST,
    SAFE_BASENAME_RE,
    DiscordPermission,
)
from web.auth import build_discord_guild_icon_url
from web.deps import (
    AuthenticatedUser,
    GuildAdminContext,
    SessionInvalidHTTPException,
    get_current_user,
    get_runtime,
    has_manage_guild_permission,
    require_guild_admin,
    require_guild_admin_mutation,
)
from web.discord_oauth import (
    DiscordOAuthError,
    DiscordRateLimitError,
    SessionInvalidError,
    get_valid_user_guilds,
)
from web.routes.guilds_common import (
    assert_actor_channel_permissions,
    assert_channels_belong_to_guild,
    assert_roles_belong_to_guild,
    count_enabled_per_guild_modules,
    guild_config_mutation_lock,
    is_guild_administrator,
    to_core_dto,
    visible_module_dtos,
)
from web.schemas import (
    DiscordChannelDTO,
    DiscordEmojiDTO,
    DiscordRoleDTO,
    DiscordStickerDTO,
    GuildCoreConfigDTO,
    GuildCoreConfigUpdateRequest,
    GuildListResponse,
    GuildOverviewResponse,
    GuildResourcesResponse,
    GuildSummary,
)

router = APIRouter(prefix="/api/guilds", tags=["guilds"])

guild_refresh_limiter = SlidingWindowRateLimiter(limit=1, window_seconds=20)


def _list_safe_filenames(directory: Path) -> list[str]:
    if not directory.is_dir():
        return []
    resolved_dir = directory.resolve()
    names: list[str] = []
    for entry in directory.iterdir():
        if (
            entry.is_file()
            and SAFE_BASENAME_RE.fullmatch(entry.name)
            and entry.suffix.lower() in ALLOWED_STATIC_IMAGE_EXTENSIONS
            and entry.resolve().is_relative_to(resolved_dir)
        ):
            names.append(entry.name)
    return sorted(names)


@router.get("", response_model=GuildListResponse)
async def list_manageable_guilds(
    request: Request,
    refresh: bool = Query(default=False),
    user: AuthenticatedUser = Depends(get_current_user),
) -> GuildListResponse:
    runtime = get_runtime(request)
    bot = runtime.bot

    if refresh:
        allowed, retry_after = guild_refresh_limiter.allow(("guild_refresh", user.user_id))
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail="伺服器清單重新整理過於頻繁，請稍後再試",
                headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
            )

    try:
        oauth_guilds = await get_valid_user_guilds(user.session, force_refresh=refresh)
    except SessionInvalidError as exc:
        raise SessionInvalidHTTPException(str(exc)) from exc
    except DiscordRateLimitError as exc:
        raise HTTPException(
            status_code=429,
            detail=exc.detail,
            headers={"Retry-After": str(max(1, math.ceil(exc.retry_after)))},
        ) from exc
    except DiscordOAuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    manageable_map: dict[int, dict[str, Any]] = {}
    for g in oauth_guilds:
        if has_manage_guild_permission(g):
            try:
                manageable_map[int(g["id"])] = g
            except (KeyError, TypeError, ValueError):
                continue

    live_bot_guilds: dict[int, Any] = {g.id: g for g in bot.guilds} if bot is not None else {}

    present_guild_ids: list[int] = [gid for gid in manageable_map if gid in live_bot_guilds]
    if user.is_developer:
        present_guild_ids.extend(gid for gid in live_bot_guilds if gid not in manageable_map)

    enabled_counts: dict[int, int] = (
        await asyncio.to_thread(runtime.config_store.count_enabled_modules_by_guild, present_guild_ids) if present_guild_ids else {}
    )

    summaries: list[GuildSummary] = []
    seen_ids: set[int] = set()

    for gid, entry in manageable_map.items():
        seen_ids.add(gid)
        live_guild = live_bot_guilds.get(gid)
        bot_present = live_guild is not None
        enabled_count = enabled_counts.get(gid, 0) if bot_present else 0
        icon_hash = live_guild.icon.key if (live_guild is not None and live_guild.icon) else entry.get("icon")
        summaries.append(
            GuildSummary(
                guild_id=gid,
                name=live_guild.name if live_guild is not None else str(entry.get("name", gid)),
                icon_url=build_discord_guild_icon_url(gid, icon_hash),
                bot_present=bot_present,
                member_count=live_guild.member_count if live_guild is not None else None,
                enabled_module_count=enabled_count,
                is_developer_view=False,
            )
        )

    if user.is_developer:
        for gid, live_guild in live_bot_guilds.items():
            if gid in seen_ids:
                continue
            enabled_count = enabled_counts.get(gid, 0)
            icon_hash = live_guild.icon.key if live_guild.icon else None
            summaries.append(
                GuildSummary(
                    guild_id=gid,
                    name=live_guild.name,
                    icon_url=build_discord_guild_icon_url(gid, icon_hash),
                    bot_present=True,
                    member_count=live_guild.member_count,
                    enabled_module_count=enabled_count,
                    is_developer_view=True,
                )
            )

    summaries.sort(key=lambda item: (not item.bot_present, item.is_developer_view, item.name.lower()))
    return GuildListResponse(guilds=summaries)


@router.get("/{guild_id}/overview", response_model=GuildOverviewResponse)
async def get_guild_overview(
    request: Request,
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> GuildOverviewResponse:
    runtime = get_runtime(request)

    def _load() -> tuple[GuildCoreConfigData, dict[str, ModuleState]]:
        return (
            runtime.config_store.get_core_config(ctx.guild_id),
            runtime.config_store.get_all_module_states(ctx.guild_id),
        )

    core_cfg, states = await asyncio.to_thread(_load)
    enabled_count, total_count = count_enabled_per_guild_modules(states)
    icon_hash = ctx.guild.icon.key if ctx.guild.icon else None

    return GuildOverviewResponse(
        guild_id=ctx.guild_id,
        name=ctx.guild.name,
        icon_url=build_discord_guild_icon_url(ctx.guild_id, icon_hash),
        bot_present=True,
        member_count=ctx.guild.member_count,
        enabled_module_count=enabled_count,
        total_module_count=total_count,
        core_config=to_core_dto(core_cfg),
        modules=visible_module_dtos(states, is_developer=ctx.user.is_developer),
    )


@router.get("/{guild_id}/resources", response_model=GuildResourcesResponse)
async def get_guild_resources(
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> GuildResourcesResponse:
    guild = ctx.guild
    can_view_all = is_guild_administrator(ctx)

    def _can_view_channel(ch: Any) -> bool:
        if can_view_all:
            return True
        if ctx.member is None:
            return False
        return bool(getattr(ch.permissions_for(ctx.member), DiscordPermission.VIEW_CHANNEL, False))

    text_channels = [
        DiscordChannelDTO(
            id=ch.id,
            name=ch.name,
            category=ch.category.name if ch.category else None,
            position=ch.position,
        )
        for ch in sorted(
            guild.text_channels,
            key=lambda c: (c.category.position if c.category else -1, c.position),
        )
        if _can_view_channel(ch)
    ]
    voice_channels = [
        DiscordChannelDTO(
            id=ch.id,
            name=ch.name,
            category=ch.category.name if ch.category else None,
            position=ch.position,
        )
        for ch in sorted(
            guild.voice_channels,
            key=lambda c: (c.category.position if c.category else -1, c.position),
        )
        if _can_view_channel(ch)
    ]
    roles = [
        DiscordRoleDTO(
            id=r.id,
            name=r.name,
            color=f"#{r.color.value:06x}",
            position=r.position,
            managed=bool(r.managed),
        )
        for r in sorted(guild.roles, key=lambda r: r.position, reverse=True)
        if not r.is_default()
    ]
    emojis = [
        DiscordEmojiDTO(
            id=e.id,
            name=e.name,
            animated=bool(e.animated),
            url=str(e.url),
        )
        for e in guild.emojis
    ]
    stickers = [
        DiscordStickerDTO(
            id=s.id,
            name=s.name,
            url=str(s.url),
        )
        for s in guild.stickers
    ]

    static_files, omikuji_files = await asyncio.to_thread(
        lambda: (
            _list_safe_filenames(STATIC_DIR),
            _list_safe_filenames(OMIKUJI_STATIC_DIR),
        )
    )

    return GuildResourcesResponse(
        text_channels=text_channels,
        voice_channels=voice_channels,
        roles=roles,
        emojis=emojis,
        stickers=stickers,
        static_files=static_files,
        omikuji_files=omikuji_files,
    )


@router.put("/{guild_id}/core", response_model=GuildCoreConfigDTO)
async def update_guild_core(
    body: GuildCoreConfigUpdateRequest,
    request: Request,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> GuildCoreConfigDTO:
    runtime = get_runtime(request)
    async with guild_config_mutation_lock(ctx.guild_id):
        existing_core = await runtime.config_store.get_core_config_async(ctx.guild_id)

        if not is_guild_administrator(ctx):
            if (
                body.channel_log_channel_id != existing_core.channel_log_channel_id
                or body.worker_channel_id != existing_core.worker_channel_id
            ):
                raise HTTPException(
                    status_code=403,
                    detail="僅限伺服器管理員（Administrator）修改紀錄備份或工作頻道設定",
                )

        assert_channels_belong_to_guild(
            ctx.guild,
            [
                body.bot_playground_channel_id,
                body.admin_channel_id,
                body.channel_log_channel_id,
                body.worker_channel_id,
                body.offtopic_channel_id,
                body.test_channel_id,
                body.tts_channel_id,
            ],
        )
        assert_roles_belong_to_guild(
            ctx.guild,
            [*body.operator_role_ids, *body.worker_role_ids],
        )

        if not is_guild_administrator(ctx):
            if body.admin_channel_id is not None and body.admin_channel_id != existing_core.admin_channel_id:
                assert_actor_channel_permissions(
                    ctx,
                    [body.admin_channel_id],
                    CHANNEL_PERM_WEBHOOK_MANAGE,
                    action_label="檢視頻道與管理 Webhook",
                )
            if body.offtopic_channel_id is not None and body.offtopic_channel_id != existing_core.offtopic_channel_id:
                if await runtime.config_store.is_module_enabled_async(ctx.guild_id, "enrich"):
                    enrich_cfg = await runtime.config_store.get_module_config_async(ctx.guild_id, "enrich")
                    if getattr(enrich_cfg, "online_remind_channel_id", None) is None:
                        assert_actor_channel_permissions(
                            ctx,
                            [body.offtopic_channel_id],
                            CHANNEL_PERM_WEBHOOK_POST,
                            action_label="檢視頻道、傳送訊息與管理 Webhook",
                        )
            changed_posting_channels = [
                new_cid
                for new_cid, old_cid in (
                    (body.bot_playground_channel_id, existing_core.bot_playground_channel_id),
                    (body.offtopic_channel_id, existing_core.offtopic_channel_id),
                    (body.test_channel_id, existing_core.test_channel_id),
                    (body.tts_channel_id, existing_core.tts_channel_id),
                )
                if new_cid is not None and new_cid != old_cid
            ]
            if changed_posting_channels:
                assert_actor_channel_permissions(
                    ctx,
                    changed_posting_channels,
                    CHANNEL_PERM_POST,
                    action_label="檢視頻道與傳送訊息",
                )

        updated = await asyncio.to_thread(
            runtime.config_store.update_core_config,
            ctx.guild_id,
            body.model_dump(mode="python"),
            ctx.user.user_id,
        )
    return to_core_dto(updated)
