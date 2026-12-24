import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status

from internal.guild_config import from_guild_local, utc_now_naive
from model import log as log_model
from model import lotto as lotto_model
from model import say as say_model
from web.deps import (
    BotRuntime,
    GuildAdminContext,
    get_runtime,
    require_guild_admin,
    require_guild_admin_mutation,
)
from web.routes.guilds_common import (
    assert_channels_belong_to_guild,
    format_utc_iso,
    is_guild_administrator,
    resolve_discord_user,
)
from web.schemas import (
    CommandLogDTO,
    CommandLogListResponse,
    LottoAddUserRequest,
    LottoPoolResponse,
    ScheduledMessageCreateRequest,
    ScheduledMessageDTO,
    ScheduledMessageListResponse,
)

router = APIRouter(prefix="/api/guilds", tags=["guilds"])


# ---------------------------------------------------------------------------
# Lotto Pool Management
# ---------------------------------------------------------------------------


def _build_lotto_response(ctx: GuildAdminContext, runtime: BotRuntime, user_ids: list[int]) -> LottoPoolResponse:
    return LottoPoolResponse(
        user_ids=user_ids,
        users=[
            resolve_discord_user(
                ctx.guild,
                runtime.bot,
                uid,
                allow_global_lookup=ctx.user.is_developer,
            )
            for uid in user_ids
        ],
    )


def _resolve_guild_channel_or_thread(guild, channel_id: int):
    if hasattr(guild, "get_channel_or_thread"):
        return guild.get_channel_or_thread(channel_id)
    return guild.get_channel(channel_id)


@router.get("/{guild_id}/lotto", response_model=LottoPoolResponse)
async def get_lotto_pool(
    ctx: GuildAdminContext = Depends(require_guild_admin),
    runtime: BotRuntime = Depends(get_runtime),
) -> LottoPoolResponse:
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return _build_lotto_response(ctx, runtime, user_ids)


@router.post("/{guild_id}/lotto", response_model=LottoPoolResponse)
async def add_lotto_user(
    body: LottoAddUserRequest,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> LottoPoolResponse:
    try:
        added = await asyncio.to_thread(lotto_model.add_user, ctx.guild_id, body.user_id)
    except lotto_model.LottoPoolLimitError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not added:
        raise HTTPException(status_code=409, detail="該使用者已在抽籤名單中")
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return _build_lotto_response(ctx, runtime, user_ids)


@router.delete("/{guild_id}/lotto/{user_id}", response_model=LottoPoolResponse)
async def remove_lotto_user(
    user_id: int,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> LottoPoolResponse:
    removed = await asyncio.to_thread(lotto_model.remove_user, ctx.guild_id, user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="該使用者不在抽籤名單中")
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return _build_lotto_response(ctx, runtime, user_ids)


# ---------------------------------------------------------------------------
# Scheduled Messages
# ---------------------------------------------------------------------------


@router.get("/{guild_id}/scheduled-messages", response_model=ScheduledMessageListResponse)
async def list_scheduled_messages(
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> ScheduledMessageListResponse:
    rows = await asyncio.to_thread(say_model.list_scheduled_by_guild, ctx.guild_id)
    if not is_guild_administrator(ctx):
        visible_rows = []
        for row in rows:
            if ctx.member is None:
                continue
            ch = _resolve_guild_channel_or_thread(ctx.guild, row.channel_id)
            if ch is None or not hasattr(ch, "permissions_for"):
                continue
            if ch.permissions_for(ctx.member).view_channel:
                visible_rows.append(row)
        rows = visible_rows
    return ScheduledMessageListResponse(
        items=[
            ScheduledMessageDTO(
                id=row.id or 0,
                guild_id=row.guild_id,
                channel_id=row.channel_id,
                message=row.message,
                scheduled_at=format_utc_iso(row.scheduled_at) or "",
            )
            for row in rows
        ]
    )


@router.post(
    "/{guild_id}/scheduled-messages",
    response_model=ScheduledMessageDTO,
    status_code=status.HTTP_201_CREATED,
)
async def create_scheduled_message(
    body: ScheduledMessageCreateRequest,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
    runtime: BotRuntime = Depends(get_runtime),
) -> ScheduledMessageDTO:
    if not ctx.user.is_developer:
        raise HTTPException(status_code=403, detail="僅限全域開發者建立排程訊息")

    assert_channels_belong_to_guild(ctx.guild, [body.channel_id], allow_voice=False)

    if not body.message.strip():
        raise HTTPException(status_code=422, detail="訊息內容不可為空")

    raw_ts = body.scheduled_at.strip()
    try:
        parsed_dt = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="排程時間格式無效，請使用 YYYY-MM-DDTHH:MM 格式") from exc

    if parsed_dt.tzinfo is None:
        core_cfg = await asyncio.to_thread(runtime.config_store.get_core_config, ctx.guild_id)
        utc_naive = from_guild_local(parsed_dt, core_cfg.timezone)
    else:
        utc_naive = parsed_dt.astimezone(timezone.utc).replace(tzinfo=None)

    if utc_naive <= utc_now_naive():
        raise HTTPException(status_code=422, detail="排程時間必須晚於目前時間")

    row = await asyncio.to_thread(
        say_model.add_schedule,
        ctx.guild_id,
        body.message,
        body.channel_id,
        utc_naive,
    )
    return ScheduledMessageDTO(
        id=row.id or 0,
        guild_id=row.guild_id,
        channel_id=row.channel_id,
        message=row.message,
        scheduled_at=format_utc_iso(row.scheduled_at) or "",
    )


@router.delete("/{guild_id}/scheduled-messages/{schedule_id}")
async def delete_scheduled_message(
    schedule_id: int,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> dict[str, bool]:
    row = await asyncio.to_thread(say_model.get_schedule_by_id_for_guild, ctx.guild_id, schedule_id)
    if row is None:
        raise HTTPException(status_code=404, detail="找不到指定的排程訊息")
    if not is_guild_administrator(ctx):
        if ctx.member is None:
            raise HTTPException(status_code=403, detail="無法驗證您在此伺服器的頻道權限")
        ch = _resolve_guild_channel_or_thread(ctx.guild, row.channel_id)
        if ch is None or not hasattr(ch, "permissions_for"):
            raise HTTPException(status_code=403, detail="僅限伺服器管理員或全域開發者刪除此排程訊息")
        perms = ch.permissions_for(ctx.member)
        if not (perms.view_channel and perms.send_messages):
            raise HTTPException(status_code=403, detail="您沒有權限管理目標頻道的排程訊息")
    deleted = await asyncio.to_thread(say_model.remove_schedule_by_id_for_guild, ctx.guild_id, schedule_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="找不到指定的排程訊息")
    return {"ok": True}


# ---------------------------------------------------------------------------
# Command Logs (Strictly Guild-Scoped)
# ---------------------------------------------------------------------------


@router.get("/{guild_id}/logs", response_model=CommandLogListResponse)
async def list_guild_command_logs(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> CommandLogListResponse:
    if not is_guild_administrator(ctx):
        raise HTTPException(status_code=403, detail="僅限伺服器管理員或全域開發者檢視指令執行紀錄")
    items, total = await asyncio.to_thread(log_model.list_logs, ctx.guild_id, limit, offset)
    return CommandLogListResponse(
        items=[
            CommandLogDTO(
                id=row.id or 0,
                guild_id=row.guild_id,
                time=format_utc_iso(row.time) or "",
                user_name=row.user_name,
                user_id=row.user_id,
                command_content=row.command_content,
            )
            for row in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
