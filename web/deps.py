import asyncio
import logging
import math
from dataclasses import dataclass
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request

from internal import db
from internal.config import CONFIG
from internal.rate_limit import SlidingWindowRateLimiter
from internal.runtime import BotRuntime
from internal.security import DiscordPermissionBit
from model import web_session as web_session_model
from model.web_session import WebSession
from web.auth import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    InvalidToken,
    constant_time_equals,
    decrypt_token,
    derive_csrf_token,
    hash_session_token,
    normalize_origin,
    register_active_session,
    revoke_active_session,
)
from web.discord_oauth import (
    DiscordOAuthError,
    DiscordRateLimitError,
    SessionInvalidError,
    get_valid_user_guilds,
)

try:
    import discord as _discord
except ImportError:  # pragma: no cover - fallback when py-cord is unavailable in minimal test envs
    _discord = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

DISCORD_PERM_ADMINISTRATOR = DiscordPermissionBit.ADMINISTRATOR
DISCORD_PERM_MANAGE_GUILD = DiscordPermissionBit.MANAGE_GUILD

auth_ip_limiter = SlidingWindowRateLimiter(
    limit=max(1, CONFIG.web.auth_rate_limit),
    window_seconds=max(1, CONFIG.web.auth_rate_window_seconds),
)
api_ip_limiter = SlidingWindowRateLimiter(
    limit=300,
    window_seconds=60,
)
unauth_api_ip_limiter = SlidingWindowRateLimiter(
    limit=60,
    window_seconds=60,
)
auth_me_ip_limiter = SlidingWindowRateLimiter(
    limit=60,
    window_seconds=60,
)
mutation_user_limiter = SlidingWindowRateLimiter(
    limit=max(1, CONFIG.web.mutation_rate_limit),
    window_seconds=max(1, CONFIG.web.mutation_rate_window_seconds),
)


class SessionInvalidHTTPException(Exception):
    """Handled by web/app.py to return 401 and clear session/csrf cookies."""

    def __init__(self, detail: str = "登入階段已失效，請重新登入") -> None:
        self.detail = detail


@dataclass
class AuthenticatedUser:
    session_id_hash: str
    user_id: int
    username: str
    global_name: Optional[str]
    avatar_hash: Optional[str]
    is_developer: bool
    session: WebSession


@dataclass
class GuildAdminContext:
    user: AuthenticatedUser
    guild_id: int
    guild: Any  # discord.Guild
    member: Any = None  # Optional[discord.Member]


def get_runtime(request: Request) -> BotRuntime:
    runtime = getattr(request.app.state, "runtime", None)
    if runtime is None:
        raise HTTPException(status_code=503, detail="伺服器尚未初始化完成")
    return runtime


async def check_auth_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    allowed, retry_after = auth_ip_limiter.allow(("auth_ip", client_ip))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="登入請求過於頻繁，請稍後再試",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


async def check_auth_me_rate_limit(request: Request) -> None:
    """Coarse per-IP rate limit on /api/auth/me to prevent random-cookie SQLite hammering."""
    client_ip = request.client.host if request.client and request.client.host else "unknown"
    allowed, retry_after = auth_me_ip_limiter.allow(("auth_me_ip", client_ip))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="請求過於頻繁，請稍後再試",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


def check_mutation_rate_limit(user: AuthenticatedUser) -> None:
    allowed, retry_after = mutation_user_limiter.allow(("api_mutation", user.user_id))
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="操作過於頻繁，請稍後再試",
            headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
        )


def verify_csrf(request: Request) -> None:
    """Enforce strict Origin check + session-bound double-submit CSRF token on mutating requests."""
    if request.method.upper() not in {"POST", "PUT", "PATCH", "DELETE"}:
        return

    origin = request.headers.get("Origin")
    expected_origin = normalize_origin(CONFIG.web.public_base_url or "")
    actual_origin = normalize_origin(origin) if origin else None
    if expected_origin is None or actual_origin is None or actual_origin != expected_origin:
        raise HTTPException(status_code=403, detail="來源驗證失敗（Origin 不符）")

    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get("X-CSRF-Token")
    if not constant_time_equals(cookie_token, header_token):
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗")

    raw_session_id = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_session_id:
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗")
    try:
        expected_csrf = derive_csrf_token(hash_session_token(raw_session_id))
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗") from exc
    if not constant_time_equals(header_token, expected_csrf):
        raise HTTPException(status_code=403, detail="CSRF 驗證失敗")


async def get_current_user(request: Request) -> AuthenticatedUser:
    raw_token = request.cookies.get(SESSION_COOKIE_NAME)
    if not raw_token:
        raise HTTPException(status_code=401, detail="尚未登入")

    token_hash = hash_session_token(raw_token)
    session_row = await asyncio.to_thread(web_session_model.get_session_by_hash, token_hash)
    if session_row is None:
        revoke_active_session(token_hash)
        raise SessionInvalidHTTPException("登入階段不存在或已登出，請重新登入")

    if session_row.expires_at <= db.utc_now_naive():
        revoke_active_session(token_hash)
        await asyncio.to_thread(web_session_model.delete_session, token_hash)
        raise SessionInvalidHTTPException("登入階段已過期，請重新登入")

    # Verify stored token can still be decrypted with current session_secret (graceful rotation)
    try:
        decrypt_token(session_row.access_token_enc)
    except InvalidToken as exc:
        revoke_active_session(token_hash)
        await asyncio.to_thread(web_session_model.delete_session, token_hash)
        raise SessionInvalidHTTPException("登入金鑰已輪替，請重新登入") from exc

    register_active_session(token_hash, session_row.expires_at)

    return AuthenticatedUser(
        session_id_hash=session_row.session_id_hash,
        user_id=session_row.user_id,
        username=session_row.username,
        global_name=session_row.global_name,
        avatar_hash=session_row.avatar_hash,
        is_developer=session_row.user_id in CONFIG.discord.developer_ids,
        session=session_row,
    )


def require_developer(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    if not user.is_developer:
        raise HTTPException(status_code=403, detail="此操作僅限全域開發者使用")
    return user


def has_manage_guild_permission(guild_entry: dict[str, Any]) -> bool:
    try:
        perms = int(guild_entry.get("permissions", 0))
    except (TypeError, ValueError):
        return False
    return bool((perms & DISCORD_PERM_MANAGE_GUILD) or (perms & DISCORD_PERM_ADMINISTRATOR))


async def _fetch_live_member_fail_closed(guild: Any, guild_id: int, user_id: int) -> Any:
    """Resolve live guild member from cache or Discord REST API; never fail open."""
    member = guild.get_member(user_id)
    if member is not None:
        return member
    if getattr(guild, "chunked", False):
        raise HTTPException(status_code=403, detail="您沒有管理此伺服器的權限")

    fetch_member = getattr(guild, "fetch_member", None)
    if fetch_member is None:
        raise HTTPException(status_code=503, detail="無法即時驗證伺服器成員權限，請稍後再試")

    try:
        member = await fetch_member(user_id)
    except Exception as exc:
        if (_discord is not None and isinstance(exc, _discord.NotFound)) or getattr(exc, "status", None) == 404:
            raise HTTPException(status_code=403, detail="您沒有管理此伺服器的權限") from exc
        if _discord is not None and isinstance(exc, _discord.HTTPException):
            logger.warning("Discord HTTP error fetching member %s for guild %s: %s", user_id, guild_id, exc)
            raise HTTPException(status_code=503, detail="無法即時驗證伺服器成員權限，請稍後再試") from exc
        logger.warning("Unexpected error fetching live member %s for guild %s: %s", user_id, guild_id, exc)
        raise HTTPException(status_code=503, detail="無法即時驗證伺服器成員權限，請稍後再試") from exc

    if member is None:
        raise HTTPException(status_code=403, detail="您沒有管理此伺服器的權限")
    return member


async def _resolve_guild_admin(
    guild_id: int,
    request: Request,
    user: AuthenticatedUser,
    *,
    allow_stale: bool,
) -> GuildAdminContext:
    runtime = get_runtime(request)
    bot = runtime.bot
    if bot is None:
        raise HTTPException(status_code=503, detail="機器人尚未連線就緒，請稍後再試")

    if not user.is_developer:
        try:
            user_guilds = await get_valid_user_guilds(user.session, allow_stale=allow_stale)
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

        target_id = str(guild_id)
        if not any(str(entry.get("id")) == target_id and has_manage_guild_permission(entry) for entry in user_guilds):
            raise HTTPException(status_code=403, detail="您沒有管理此伺服器的權限")

    guild = bot.get_guild(guild_id)
    if guild is None:
        raise HTTPException(status_code=404, detail="找不到此伺服器，或機器人尚未加入此伺服器")

    live_member: Any = None
    if not user.is_developer:
        live_member = await _fetch_live_member_fail_closed(guild, guild_id, user.user_id)
        perms = live_member.guild_permissions
        if not (perms.administrator or perms.manage_guild):
            raise HTTPException(status_code=403, detail="您沒有管理此伺服器的權限")
    else:
        live_member = guild.get_member(user.user_id)

    return GuildAdminContext(user=user, guild_id=guild_id, guild=guild, member=live_member)


async def require_guild_admin(
    guild_id: int,
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> GuildAdminContext:
    return await _resolve_guild_admin(
        guild_id,
        request,
        user,
        allow_stale=True,
    )


async def require_mutation_guard(
    request: Request,
    user: AuthenticatedUser = Depends(get_current_user),
) -> AuthenticatedUser:
    verify_csrf(request)
    check_mutation_rate_limit(user)
    return user


async def require_developer_mutation(
    request: Request,
    user: AuthenticatedUser = Depends(require_developer),
) -> AuthenticatedUser:
    verify_csrf(request)
    check_mutation_rate_limit(user)
    return user


async def require_guild_admin_mutation(
    guild_id: int,
    request: Request,
    _csrf: None = Depends(verify_csrf),
    user: AuthenticatedUser = Depends(get_current_user),
) -> GuildAdminContext:
    check_mutation_rate_limit(user)
    return await _resolve_guild_admin(
        guild_id,
        request,
        user,
        allow_stale=False,
    )
