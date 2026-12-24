import asyncio
import logging
import math
import re
import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request

from web.deps import (
    AuthenticatedUser,
    get_runtime,
    require_developer,
    require_developer_mutation,
)
from web.discord_oauth import user_guild_cache
from web.schemas import (
    AdminActionResponse,
    AdminCogItem,
    AdminCogsResponse,
    AdminStatusResponse,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/admin", tags=["admin"])

ROOT_DIR = Path(__file__).resolve().parents[2]
COG_DIR = ROOT_DIR / "cog"
_SAFE_COG_NAME_RE = re.compile(r"^[a-z0-9_]+$")


def _discover_disk_cogs() -> list[str]:
    if not COG_DIR.is_dir():
        return []
    names: list[str] = []
    for path in COG_DIR.iterdir():
        if path.is_file() and path.suffix == ".py" and not path.stem.startswith("_") and _SAFE_COG_NAME_RE.fullmatch(path.stem):
            names.append(path.stem)
    return sorted(names)


@router.get("/status", response_model=AdminStatusResponse)
async def get_admin_status(
    request: Request,
    _user: AuthenticatedUser = Depends(require_developer),
) -> AdminStatusResponse:
    runtime = get_runtime(request)
    bot = runtime.bot

    bot_ready = bool(bot is not None and bot.is_ready())
    latency_ms = None
    if bot is not None and bot_ready:
        raw_latency = getattr(bot, "latency", None)
        if isinstance(raw_latency, (int, float)) and not math.isnan(raw_latency) and not math.isinf(raw_latency):
            latency_ms = round(raw_latency * 1000.0, 2)

    uptime_seconds = round(max(0.0, time.monotonic() - runtime.started_at), 1)
    guild_count = len(bot.guilds) if bot is not None else 0
    loaded_cogs = [k.removeprefix("cog.") for k in sorted(bot.extensions.keys())] if bot is not None else []

    active_recordings: list[int] = []
    if bot is not None:
        record_cog = bot.get_cog("Record")
        if record_cog is not None:
            sessions = getattr(record_cog, "sessions", None)
            if isinstance(sessions, dict):
                active_recordings = [int(gid) for gid in sessions.keys()]
            else:
                legacy_map = getattr(record_cog, "recording_timestamps", None)
                if isinstance(legacy_map, dict):
                    active_recordings = [int(gid) for gid in legacy_map.keys()]

    return AdminStatusResponse(
        bot_ready=bot_ready,
        latency_ms=latency_ms,
        uptime_seconds=uptime_seconds,
        guild_count=guild_count,
        loaded_cogs=loaded_cogs,
        active_recordings=active_recordings,
    )


@router.get("/cogs", response_model=AdminCogsResponse)
async def list_cogs(
    request: Request,
    _user: AuthenticatedUser = Depends(require_developer),
) -> AdminCogsResponse:
    runtime = get_runtime(request)
    bot = runtime.bot
    loaded_set = {k.removeprefix("cog.") for k in bot.extensions.keys() if k.startswith("cog.")} if bot is not None else set()
    disk_cogs = await asyncio.to_thread(_discover_disk_cogs)
    all_names = sorted(set(disk_cogs) | loaded_set)
    return AdminCogsResponse(cogs=[AdminCogItem(name=name, loaded=name in loaded_set) for name in all_names])


@router.post("/cogs/{cog_name}/reload", response_model=AdminActionResponse)
async def reload_cog(
    cog_name: str,
    request: Request,
    user: AuthenticatedUser = Depends(require_developer_mutation),
) -> AdminActionResponse:
    cog_name = cog_name.removeprefix("cog.")
    if cog_name.startswith("_") or not _SAFE_COG_NAME_RE.fullmatch(cog_name):
        raise HTTPException(status_code=400, detail="無效的 Cog 名稱")

    runtime = get_runtime(request)
    bot = runtime.bot
    if bot is None:
        raise HTTPException(status_code=503, detail="機器人尚未連線就緒")

    disk_cogs = set(await asyncio.to_thread(_discover_disk_cogs))
    if cog_name not in disk_cogs:
        raise HTTPException(status_code=404, detail=f"找不到允許載入的 Cog：{cog_name}")

    ext_name = f"cog.{cog_name}"
    was_loaded = ext_name in bot.extensions
    try:
        if was_loaded:
            bot.reload_extension(ext_name)
        else:
            bot.load_extension(ext_name)
    except Exception as exc:
        logger.error("Failed to reload extension %s requested by %s: %s", ext_name, user.user_id, exc, exc_info=True)
        action_label = "重新載入" if was_loaded else "載入"
        raise HTTPException(status_code=500, detail=f"{action_label} {ext_name} 失敗，請檢視伺服器紀錄") from exc

    action_verb = "reloaded" if was_loaded else "loaded"
    logger.info("Developer %s %s extension %s via Web UI", user.user_id, action_verb, ext_name)
    action_label = "重新載入" if was_loaded else "載入"
    return AdminActionResponse(ok=True, message=f"已成功{action_label} {ext_name}")


@router.post("/cache/clear", response_model=AdminActionResponse)
async def clear_caches(
    request: Request,
    user: AuthenticatedUser = Depends(require_developer_mutation),
) -> AdminActionResponse:
    runtime = get_runtime(request)
    runtime.config_store.invalidate(None)
    user_guild_cache.clear()
    logger.info("Developer %s cleared config_store and user_guild_cache via Web UI", user.user_id)
    return AdminActionResponse(ok=True, message="已清除伺服器設定快取與 Discord 伺服器清單快取")


@router.post("/restart", response_model=AdminActionResponse)
async def restart_bot(
    request: Request,
    user: AuthenticatedUser = Depends(require_developer_mutation),
) -> AdminActionResponse:
    runtime = get_runtime(request)
    logger.info("Developer %s requested full bot+web restart via Web UI", user.user_id)

    # Delay slightly so the HTTP 200 response flushes cleanly before Uvicorn shuts down
    loop = asyncio.get_running_loop()
    loop.call_later(0.3, runtime.request_restart)

    return AdminActionResponse(ok=True, message="已排程安全重新啟動機器人與設定面板...")
