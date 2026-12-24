import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query

from model import log as log_model
from model import lotto as lotto_model
from model import say as say_model
from web.deps import (
    GuildAdminContext,
    require_guild_admin,
    require_guild_admin_mutation,
)
from web.routes.guilds_common import format_utc_iso
from web.schemas import (
    CommandLogDTO,
    CommandLogListResponse,
    LottoAddUserRequest,
    LottoPoolResponse,
    ScheduledMessageDTO,
    ScheduledMessageListResponse,
)

router = APIRouter(prefix="/api/guilds", tags=["guilds"])


# ---------------------------------------------------------------------------
# Lotto Pool Management
# ---------------------------------------------------------------------------


@router.get("/{guild_id}/lotto", response_model=LottoPoolResponse)
async def get_lotto_pool(
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> LottoPoolResponse:
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return LottoPoolResponse(user_ids=user_ids)


@router.post("/{guild_id}/lotto", response_model=LottoPoolResponse)
async def add_lotto_user(
    body: LottoAddUserRequest,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> LottoPoolResponse:
    added = await asyncio.to_thread(lotto_model.add_user, ctx.guild_id, body.user_id)
    if not added:
        raise HTTPException(status_code=409, detail="該使用者已在抽籤名單中")
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return LottoPoolResponse(user_ids=user_ids)


@router.delete("/{guild_id}/lotto/{user_id}", response_model=LottoPoolResponse)
async def remove_lotto_user(
    user_id: int,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> LottoPoolResponse:
    removed = await asyncio.to_thread(lotto_model.remove_user, ctx.guild_id, user_id)
    if not removed:
        raise HTTPException(status_code=404, detail="該使用者不在抽籤名單中")
    user_ids = await asyncio.to_thread(lotto_model.list_pool, ctx.guild_id)
    return LottoPoolResponse(user_ids=user_ids)


# ---------------------------------------------------------------------------
# Scheduled Messages
# ---------------------------------------------------------------------------


@router.get("/{guild_id}/scheduled-messages", response_model=ScheduledMessageListResponse)
async def list_scheduled_messages(
    ctx: GuildAdminContext = Depends(require_guild_admin),
) -> ScheduledMessageListResponse:
    rows = await asyncio.to_thread(say_model.list_scheduled_by_guild, ctx.guild_id)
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


@router.delete("/{guild_id}/scheduled-messages/{schedule_id}")
async def delete_scheduled_message(
    schedule_id: int,
    ctx: GuildAdminContext = Depends(require_guild_admin_mutation),
) -> dict[str, bool]:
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
