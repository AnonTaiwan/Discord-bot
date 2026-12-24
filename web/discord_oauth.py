import asyncio
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from internal import db
from internal.config import CONFIG
from model import web_session as web_session_model
from model.web_session import WebSession
from web.auth import InvalidToken, decrypt_token, encrypt_token, revoke_active_session

logger = logging.getLogger(__name__)

DISCORD_API_BASE = "https://discord.com/api/v10"
DISCORD_AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
OAUTH_SCOPES = "identify guilds"
HTTP_TIMEOUT_SECONDS = 10.0
GUILD_CACHE_TTL_SECONDS = 60.0
GUILD_CACHE_STALE_FALLBACK_SECONDS = 300.0
GUILD_CACHE_MAX_ENTRIES = 1024


class DiscordOAuthError(Exception):
    def __init__(self, detail: str, status_code: int = 502) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


class DiscordUnauthorizedError(DiscordOAuthError):
    def __init__(self, detail: str = "Discord 存取權杖已失效") -> None:
        super().__init__(detail=detail, status_code=401)


class DiscordRateLimitError(DiscordOAuthError):
    def __init__(self, retry_after: float = 5.0) -> None:
        super().__init__(detail="Discord API 速率受限，請稍後再試", status_code=429)
        self.retry_after = max(1.0, float(retry_after))


class SessionInvalidError(Exception):
    """Raised when a stored WebSession can no longer be decrypted or refreshed."""


class UserGuildCache:
    """In-memory per-user bounded TTL cache for Discord /users/@me/guilds responses."""

    def __init__(
        self,
        ttl_seconds: float = GUILD_CACHE_TTL_SECONDS,
        max_entries: int = GUILD_CACHE_MAX_ENTRIES,
        stale_max_age: float = GUILD_CACHE_STALE_FALLBACK_SECONDS,
    ) -> None:
        self._ttl = ttl_seconds
        self._max_entries = max(1, int(max_entries))
        self._stale_max_age = stale_max_age
        self._entries: dict[int, tuple[float, list[dict[str, Any]]]] = {}

    def _prune_expired(self, now: float) -> None:
        expired_keys = [uid for uid, (ts, _guilds) in self._entries.items() if (now - ts) >= self._stale_max_age]
        for uid in expired_keys:
            self._entries.pop(uid, None)

    def get(self, user_id: int) -> Optional[list[dict[str, Any]]]:
        entry = self._entries.get(user_id)
        if entry is None:
            return None
        ts, guilds = entry
        age = time.monotonic() - ts
        if age < self._ttl:
            return guilds
        if age >= self._stale_max_age:
            self._entries.pop(user_id, None)
        return None

    def get_stale(self, user_id: int, max_age: float = GUILD_CACHE_STALE_FALLBACK_SECONDS) -> Optional[list[dict[str, Any]]]:
        entry = self._entries.get(user_id)
        if entry is None:
            return None
        ts, guilds = entry
        age = time.monotonic() - ts
        if age < max_age:
            return guilds
        if age >= max(max_age, self._stale_max_age):
            self._entries.pop(user_id, None)
        return None

    def set(self, user_id: int, guilds: list[dict[str, Any]]) -> None:
        now = time.monotonic()
        self._entries.pop(user_id, None)
        if len(self._entries) >= self._max_entries:
            self._prune_expired(now)
        while len(self._entries) >= self._max_entries:
            oldest_key = next(iter(self._entries))
            self._entries.pop(oldest_key, None)
        self._entries[user_id] = (now, guilds)

    def invalidate(self, user_id: int) -> None:
        self._entries.pop(user_id, None)

    def clear(self) -> None:
        self._entries.clear()


user_guild_cache = UserGuildCache()

_session_locks: dict[str, asyncio.Lock] = {}
_session_lock_refs: dict[str, int] = {}
_http_client: Optional[httpx.AsyncClient] = None


def _get_http_client() -> httpx.AsyncClient:
    """Return a shared, pooled AsyncClient for Discord OAuth2/API requests."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=HTTP_TIMEOUT_SECONDS,
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
    return _http_client


async def close_http_client() -> None:
    """Close the shared Discord OAuth2 AsyncClient if open."""
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


@asynccontextmanager
async def _acquire_session_lock(session_id_hash: str) -> AsyncIterator[None]:
    lock = _session_locks.get(session_id_hash)
    if lock is None:
        lock = asyncio.Lock()
        _session_locks[session_id_hash] = lock
    _session_lock_refs[session_id_hash] = _session_lock_refs.get(session_id_hash, 0) + 1
    try:
        async with lock:
            yield
    finally:
        remaining = _session_lock_refs.get(session_id_hash, 1) - 1
        if remaining <= 0:
            _session_lock_refs.pop(session_id_hash, None)
            _session_locks.pop(session_id_hash, None)
        else:
            _session_lock_refs[session_id_hash] = remaining


def get_redirect_uri() -> str:
    base = (CONFIG.web.public_base_url or "http://localhost:8000").rstrip("/")
    return f"{base}/api/auth/callback"


def build_authorize_url(state: str, code_challenge: str) -> str:
    params = {
        "client_id": CONFIG.discord.client_id,
        "response_type": "code",
        "redirect_uri": get_redirect_uri(),
        "scope": OAUTH_SCOPES,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{DISCORD_AUTHORIZE_URL}?{urlencode(params)}"


def _extract_retry_after(resp: httpx.Response) -> float:
    header_val = resp.headers.get("Retry-After")
    if header_val:
        try:
            return max(1.0, float(header_val))
        except ValueError:
            pass
    try:
        payload = resp.json()
        if isinstance(payload, dict) and "retry_after" in payload:
            return max(1.0, float(payload["retry_after"]))
    except Exception:
        pass
    return 5.0


async def exchange_code(code: str, code_verifier: str) -> dict[str, Any]:
    data = {
        "client_id": CONFIG.discord.client_id,
        "client_secret": CONFIG.discord.client_secret,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": get_redirect_uri(),
        "code_verifier": code_verifier,
    }
    try:
        client = _get_http_client()
        resp = await client.post(
            f"{DISCORD_API_BASE}/oauth2/token",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as exc:
        logger.warning("Discord token exchange network error: %s", exc)
        raise DiscordOAuthError("無法連線至 Discord OAuth2 服務") from exc

    if resp.status_code == 429:
        raise DiscordRateLimitError(_extract_retry_after(resp))
    if resp.status_code >= 400:
        logger.warning("Discord token exchange failed with status %s", resp.status_code)
        raise DiscordOAuthError("Discord 授權碼驗證失敗，請重新登入", status_code=400)

    payload = resp.json()
    if not isinstance(payload, dict) or "access_token" not in payload:
        raise DiscordOAuthError("Discord 回傳了無效的權杖格式")
    return payload


async def refresh_access_token(refresh_token: str) -> dict[str, Any]:
    data = {
        "client_id": CONFIG.discord.client_id,
        "client_secret": CONFIG.discord.client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    }
    try:
        client = _get_http_client()
        resp = await client.post(
            f"{DISCORD_API_BASE}/oauth2/token",
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
    except httpx.HTTPError as exc:
        logger.warning("Discord token refresh network error: %s", exc)
        raise DiscordOAuthError("無法連線至 Discord 更新登入權杖") from exc

    if resp.status_code == 429:
        raise DiscordRateLimitError(_extract_retry_after(resp))
    if resp.status_code in (400, 401):
        raise DiscordUnauthorizedError("Discord 登入階段已過期，請重新登入")
    if resp.status_code >= 400:
        raise DiscordOAuthError("無法更新 Discord 存取權杖")

    payload = resp.json()
    if not isinstance(payload, dict) or "access_token" not in payload:
        raise DiscordUnauthorizedError("Discord 回傳了無效的更新權杖格式")
    return payload


async def fetch_current_user(access_token: str) -> dict[str, Any]:
    try:
        client = _get_http_client()
        resp = await client.get(
            f"{DISCORD_API_BASE}/users/@me",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except httpx.HTTPError as exc:
        logger.warning("Discord /users/@me network error: %s", exc)
        raise DiscordOAuthError("無法取得 Discord 使用者資訊") from exc

    if resp.status_code == 429:
        raise DiscordRateLimitError(_extract_retry_after(resp))
    if resp.status_code == 401:
        raise DiscordUnauthorizedError()
    if resp.status_code >= 400:
        raise DiscordOAuthError("取得 Discord 使用者資訊失敗")

    payload = resp.json()
    if not isinstance(payload, dict) or "id" not in payload:
        raise DiscordOAuthError("Discord 使用者資訊格式無效")
    return payload


async def fetch_user_guilds(access_token: str) -> list[dict[str, Any]]:
    try:
        client = _get_http_client()
        resp = await client.get(
            f"{DISCORD_API_BASE}/users/@me/guilds",
            headers={"Authorization": f"Bearer {access_token}"},
        )
    except httpx.HTTPError as exc:
        logger.warning("Discord /users/@me/guilds network error: %s", exc)
        raise DiscordOAuthError("無法取得 Discord 伺服器清單") from exc

    if resp.status_code == 429:
        raise DiscordRateLimitError(_extract_retry_after(resp))
    if resp.status_code == 401:
        raise DiscordUnauthorizedError()
    if resp.status_code >= 400:
        raise DiscordOAuthError("取得 Discord 伺服器清單失敗")

    payload = resp.json()
    if not isinstance(payload, list):
        raise DiscordOAuthError("Discord 伺服器清單格式無效")
    return payload


async def _invalidate_and_delete_session(session_row: WebSession) -> None:
    revoke_active_session(session_row.session_id_hash)
    user_guild_cache.invalidate(session_row.user_id)
    await asyncio.to_thread(web_session_model.delete_session, session_row.session_id_hash)


async def _refresh_session_tokens(session_row: WebSession) -> str:
    if not session_row.refresh_token_enc:
        await _invalidate_and_delete_session(session_row)
        raise SessionInvalidError("登入階段已過期，請重新登入")

    try:
        refresh_token = decrypt_token(session_row.refresh_token_enc)
    except InvalidToken as exc:
        await _invalidate_and_delete_session(session_row)
        raise SessionInvalidError("登入階段已失效，請重新登入") from exc

    try:
        token_data = await refresh_access_token(refresh_token)
    except DiscordUnauthorizedError as exc:
        await _invalidate_and_delete_session(session_row)
        raise SessionInvalidError("登入階段已過期，請重新登入") from exc

    new_access = token_data["access_token"]
    new_refresh = token_data.get("refresh_token")
    expires_in = int(token_data.get("expires_in", 3600))
    new_expires_at = db.utc_now_naive() + timedelta(seconds=expires_in)

    new_access_enc = encrypt_token(new_access)
    new_refresh_enc = encrypt_token(new_refresh) if new_refresh else None

    await asyncio.to_thread(
        web_session_model.update_session_tokens,
        session_row.session_id_hash,
        access_token_enc=new_access_enc,
        refresh_token_enc=new_refresh_enc,
        token_expires_at=new_expires_at,
    )
    session_row.access_token_enc = new_access_enc
    if new_refresh_enc is not None:
        session_row.refresh_token_enc = new_refresh_enc
    session_row.token_expires_at = new_expires_at
    return new_access


async def get_valid_user_guilds(
    session_row: WebSession,
    *,
    force_refresh: bool = False,
    allow_stale: bool = True,
) -> list[dict[str, Any]]:
    """Return user's Discord guilds using 60s TTL cache, auto-refreshing OAuth tokens when needed."""
    if not force_refresh:
        cached = user_guild_cache.get(session_row.user_id)
        if cached is not None:
            return cached

    async with _acquire_session_lock(session_row.session_id_hash):
        # Re-check cache after acquiring lock so parallel requests share the freshly fetched result
        if not force_refresh:
            cached = user_guild_cache.get(session_row.user_id)
            if cached is not None:
                return cached

        # Reload latest session tokens from DB in case another request already rotated them
        latest_session = await asyncio.to_thread(web_session_model.get_session_by_hash, session_row.session_id_hash)
        if latest_session is None or latest_session.expires_at <= db.utc_now_naive():
            revoke_active_session(session_row.session_id_hash)
            user_guild_cache.invalidate(session_row.user_id)
            raise SessionInvalidError("登入階段已過期，請重新登入")

        session_row.access_token_enc = latest_session.access_token_enc
        session_row.refresh_token_enc = latest_session.refresh_token_enc
        session_row.token_expires_at = latest_session.token_expires_at

        try:
            access_token = decrypt_token(session_row.access_token_enc)
        except InvalidToken as exc:
            await _invalidate_and_delete_session(session_row)
            raise SessionInvalidError("登入階段已失效，請重新登入") from exc

        refreshed = False
        if session_row.token_expires_at <= db.utc_now_naive() + timedelta(seconds=60):
            access_token = await _refresh_session_tokens(session_row)
            refreshed = True

        try:
            guilds = await fetch_user_guilds(access_token)
        except DiscordUnauthorizedError as exc:
            if refreshed:
                await _invalidate_and_delete_session(session_row)
                raise SessionInvalidError("登入階段已過期，請重新登入") from exc
            access_token = await _refresh_session_tokens(session_row)
            try:
                guilds = await fetch_user_guilds(access_token)
            except DiscordUnauthorizedError as refresh_exc:
                await _invalidate_and_delete_session(session_row)
                raise SessionInvalidError("登入階段已過期，請重新登入") from refresh_exc
        except DiscordRateLimitError:
            if allow_stale and not force_refresh:
                stale = user_guild_cache.get_stale(session_row.user_id)
                if stale is not None:
                    logger.warning("Discord /users/@me/guilds rate limited for user %s; serving stale cache", session_row.user_id)
                    return stale
            raise

        user_guild_cache.set(session_row.user_id, guilds)
        return guilds
