import asyncio
import math
import re
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from internal import db
from internal.config import CONFIG
from internal.runtime import BotRuntime
from model import web_session as web_session_model
from web.auth import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    clear_session_cookies,
    constant_time_equals,
    derive_csrf_token,
    hash_session_token,
    is_active_session_cached,
    is_session_revoked_cached,
    normalize_origin,
    register_active_session,
    revoke_active_session,
)
from web.deps import SessionInvalidHTTPException, api_ip_limiter, unauth_api_ip_limiter
from web.discord_oauth import close_http_client
from web.routes import admin, auth, guilds

ROOT_DIR = Path(__file__).resolve().parents[1]
FRONTEND_DIST_DIR = ROOT_DIR / "frontend" / "dist"

MAX_UNAUTH_API_BODY_BYTES = 64 * 1024  # 64 KiB cap for unauthenticated API requests
MAX_API_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB default API body cap
MAX_ENRICH_BODY_BYTES = 12 * 1024 * 1024  # 12 MiB cap for enrich persona base64 avatars
_ENRICH_UPLOAD_PATH_RE = re.compile(r"^/api/guilds/\d+/enrich/profiles(?:/\d+)?$")

CSP_HEADER_VALUE = (
    "default-src 'self'; "
    "base-uri 'none'; "
    "form-action 'self'; "
    "object-src 'none'; "
    "img-src 'self' https://cdn.discordapp.com data:; "
    "style-src 'self' 'unsafe-inline'; "
    "script-src 'self'; "
    "connect-src 'self'; "
    "frame-ancestors 'none';"
)


def _extract_cookies(headers: Iterable[tuple[bytes, bytes]]) -> dict[str, str]:
    cookies: dict[str, str] = {}
    for header_name, header_value in headers:
        if header_name.lower() != b"cookie":
            continue
        raw_cookie = header_value.decode("latin-1")
        for part in raw_cookie.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            name = name.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
                value = value[1:-1]
            if name:
                cookies[name] = value
    return cookies


async def _resolve_active_session_hash(cookies: dict[str, str]) -> Optional[str]:
    """Verify HMAC-bound session cookies and confirm the session is active and non-expired."""
    raw_session_id = cookies.get(SESSION_COOKIE_NAME)
    csrf_cookie = cookies.get(CSRF_COOKIE_NAME)
    if not raw_session_id or not csrf_cookie:
        return None
    token_hash = hash_session_token(raw_session_id)
    try:
        expected_csrf = derive_csrf_token(token_hash)
    except ValueError:
        return None
    if not constant_time_equals(csrf_cookie, expected_csrf):
        return None

    if is_active_session_cached(token_hash):
        return token_hash
    if is_session_revoked_cached(token_hash):
        return None

    session_row = await asyncio.to_thread(web_session_model.get_session_by_hash, token_hash)
    if session_row is None or session_row.expires_at <= db.utc_now_naive():
        revoke_active_session(token_hash)
        return None

    register_active_session(token_hash, session_row.expires_at)
    return token_hash


def _has_verified_csrf_session(
    headers: Iterable[tuple[bytes, bytes]],
    cookies: dict[str, str],
    active_session_hash: str,
) -> bool:
    """Require valid Origin + HMAC-verified CSRF header/cookie pair for an active session."""
    csrf_cookie = cookies.get(CSRF_COOKIE_NAME)
    if not active_session_hash or not csrf_cookie:
        return False

    origin_value: Optional[str] = None
    csrf_header: Optional[str] = None
    for header_name, header_value in headers:
        lower = header_name.lower()
        if lower == b"origin":
            if origin_value is not None:
                return False
            origin_value = header_value.decode("latin-1").strip()
        elif lower == b"x-csrf-token":
            if csrf_header is not None:
                return False
            csrf_header = header_value.decode("latin-1").strip()

    expected_origin = normalize_origin(CONFIG.web.public_base_url or "")
    actual_origin = normalize_origin(origin_value) if origin_value else None
    if expected_origin is None or actual_origin is None or actual_origin != expected_origin:
        return False

    if not constant_time_equals(csrf_cookie, csrf_header):
        return False

    try:
        expected_csrf = derive_csrf_token(active_session_hash)
    except ValueError:
        return False
    return constant_time_equals(csrf_header, expected_csrf)


class _BodyTooLargeError(Exception):
    """Internal signal raised when a streaming request body exceeds its configured byte limit."""


class _BodySizeLimitMiddleware:
    """Pure ASGI middleware enforcing pre-auth IP rate limits and verified body size caps."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if not path.startswith("/api/"):
            await self.app(scope, receive, send)
            return

        headers = scope.get("headers", ())
        client = scope.get("client")
        client_ip = client[0] if client and client[0] else "unknown"

        # Coarse per-IP ceiling across all /api/* traffic
        ip_allowed, ip_retry_after = api_ip_limiter.allow(("api_ip", client_ip))
        if not ip_allowed:
            response = JSONResponse(
                status_code=429,
                content={"detail": "請求過於頻繁，請稍後再試"},
                headers={"Retry-After": str(max(1, math.ceil(ip_retry_after)))},
            )
            await response(scope, receive, send)
            return

        cookies = _extract_cookies(headers)
        active_session_hash = await _resolve_active_session_hash(cookies)

        # Stricter per-IP rate limit for unauthenticated / forged / revoked / expired /api/* traffic
        if active_session_hash is None:
            allowed, retry_after = unauth_api_ip_limiter.allow(("unauth_api_ip", client_ip))
            if not allowed:
                response = JSONResponse(
                    status_code=429,
                    content={"detail": "請求過於頻繁，請稍後再試"},
                    headers={"Retry-After": str(max(1, math.ceil(retry_after)))},
                )
                await response(scope, receive, send)
                return

        method = scope.get("method", "").upper()
        if method not in {"POST", "PUT", "PATCH"}:
            await self.app(scope, receive, send)
            return

        if active_session_hash is None or not _has_verified_csrf_session(headers, cookies, active_session_hash):
            limit = MAX_UNAUTH_API_BODY_BYTES
        elif _ENRICH_UPLOAD_PATH_RE.fullmatch(path):
            limit = MAX_ENRICH_BODY_BYTES
        else:
            limit = MAX_API_BODY_BYTES

        for header_name, header_value in headers:
            if header_name.lower() == b"content-length":
                try:
                    content_length = int(header_value.decode("latin-1").strip())
                except ValueError:
                    response = JSONResponse(status_code=400, content={"detail": "無效的 Content-Length 標頭"})
                    await response(scope, receive, send)
                    return
                if content_length < 0:
                    response = JSONResponse(status_code=400, content={"detail": "無效的 Content-Length 標頭"})
                    await response(scope, receive, send)
                    return
                if content_length > limit:
                    response = JSONResponse(status_code=413, content={"detail": "請求內容過大"})
                    await response(scope, receive, send)
                    return

        total_bytes = 0
        response_started = False

        async def _limited_receive() -> Message:
            nonlocal total_bytes
            message = await receive()
            if message["type"] == "http.request":
                total_bytes += len(message.get("body", b""))
                if total_bytes > limit:
                    raise _BodyTooLargeError()
            return message

        async def _wrapped_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, _limited_receive, _wrapped_send)
        except _BodyTooLargeError:
            if not response_started:
                response = JSONResponse(status_code=413, content={"detail": "請求內容過大"})
                await response(scope, receive, send)
        except ClientDisconnect:
            if not response_started:
                response = JSONResponse(status_code=499, content={"detail": "連線已中斷"})
                try:
                    await response(scope, receive, send)
                except Exception:
                    pass


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        yield
    finally:
        await close_http_client()


def create_app(runtime: BotRuntime) -> FastAPI:
    app = FastAPI(
        title="Discord 機器人設定面板 API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=_lifespan,
    )
    app.state.runtime = runtime

    @app.exception_handler(SessionInvalidHTTPException)
    async def _handle_invalid_session(_request: Request, exc: SessionInvalidHTTPException) -> JSONResponse:
        response = JSONResponse(status_code=401, content={"detail": exc.detail})
        clear_session_cookies(response)
        return response

    app.add_middleware(_BodySizeLimitMiddleware)

    @app.middleware("http")
    async def _security_headers_middleware(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = CSP_HEADER_VALUE
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    app.include_router(auth.router)
    app.include_router(guilds.router)
    app.include_router(admin.router)

    @app.get("/api/healthz", tags=["health"])
    async def healthz() -> dict[str, Any]:
        bot_name: Optional[str] = None
        bot_avatar_url: Optional[str] = None
        bot_user = getattr(getattr(runtime, "bot", None), "user", None)
        if bot_user is not None:
            bot_name = getattr(bot_user, "display_name", None) or getattr(bot_user, "name", None)
            display_avatar = getattr(bot_user, "display_avatar", None)
            if display_avatar is not None:
                try:
                    bot_avatar_url = str(display_avatar.with_size(128).url)
                except Exception:
                    bot_avatar_url = str(getattr(display_avatar, "url", "")) or None
        return {"ok": True, "bot_name": bot_name, "bot_avatar_url": bot_avatar_url}

    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")

        index_file = FRONTEND_DIST_DIR / "index.html"
        if not index_file.is_file():
            return HTMLResponse(
                content=(
                    "<!doctype html><html lang='zh-Hant'><head><meta charset='utf-8'>"
                    "<title>設定面板尚未建置</title></head>"
                    "<body style='font-family:system-ui,sans-serif;padding:2rem;line-height:1.6'>"
                    "<h1>前端設定面板尚未建置</h1>"
                    "<p>Discord 機器人與後端 API 運作正常，但找不到 <code>frontend/dist/index.html</code>。</p>"
                    "<p>請在專案目錄執行：<code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code></p>"
                    "</body></html>"
                ),
                status_code=503,
            )

        if full_path:
            dist_root = FRONTEND_DIST_DIR.resolve()
            candidate = (dist_root / full_path).resolve()
            if candidate.is_relative_to(dist_root) and candidate.is_file():
                return FileResponse(candidate)

        return FileResponse(index_file)

    return app
