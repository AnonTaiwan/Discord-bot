import asyncio
import logging
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse, RedirectResponse

from internal import db
from model import web_session as web_session_model
from web.auth import (
    OAUTH_NEXT_COOKIE_NAME,
    OAUTH_STATE_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    build_bot_invite_url,
    build_discord_avatar_url,
    clear_oauth_state_cookies,
    clear_session_cookies,
    constant_time_equals,
    decode_oauth_state_cookie,
    derive_csrf_token,
    derive_pkce_challenge,
    encrypt_token,
    generate_token,
    hash_session_token,
    register_active_session,
    revoke_active_session,
    set_oauth_state_cookies,
    set_session_cookies,
    validate_next_path,
)
from web.deps import (
    AuthenticatedUser,
    check_auth_me_rate_limit,
    check_auth_rate_limit,
    get_current_user,
    require_mutation_guard,
)
from web.discord_oauth import (
    DiscordOAuthError,
    DiscordRateLimitError,
    build_authorize_url,
    exchange_code,
    fetch_current_user,
    user_guild_cache,
)
from web.schemas import AuthMeResponse

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/login", dependencies=[Depends(check_auth_rate_limit)])
async def oauth_login(next: Optional[str] = Query(default=None)) -> RedirectResponse:
    next_path = validate_next_path(next, default="/dashboard")
    state = generate_token(32)
    code_verifier = generate_token(32)
    code_challenge = derive_pkce_challenge(code_verifier)
    authorize_url = build_authorize_url(state, code_challenge=code_challenge)

    response = RedirectResponse(url=authorize_url, status_code=302)
    set_oauth_state_cookies(response, state=state, next_path=next_path, code_verifier=code_verifier)
    return response


@router.get("/callback", dependencies=[Depends(check_auth_rate_limit)])
async def oauth_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
) -> Response:
    if error or not code or not state:
        response = RedirectResponse(url="/login?error=oauth_cancelled", status_code=302)
        clear_oauth_state_cookies(response)
        return response

    oauth_cookie = decode_oauth_state_cookie(request.cookies.get(OAUTH_STATE_COOKIE_NAME))
    if oauth_cookie is None:
        response = RedirectResponse(url="/login?error=invalid_state", status_code=302)
        clear_oauth_state_cookies(response)
        return response

    expected_state, code_verifier = oauth_cookie
    if not constant_time_equals(expected_state, state):
        response = RedirectResponse(url="/login?error=invalid_state", status_code=302)
        clear_oauth_state_cookies(response)
        return response

    next_path = validate_next_path(request.cookies.get(OAUTH_NEXT_COOKIE_NAME), default="/dashboard")

    try:
        token_data = await exchange_code(code, code_verifier=code_verifier)
        access_token = token_data["access_token"]
        refresh_token = token_data.get("refresh_token")
        expires_in = int(token_data.get("expires_in", 3600))
        user_data = await fetch_current_user(access_token)
    except DiscordRateLimitError:
        logger.warning("OAuth callback hit Discord rate limit")
        response = RedirectResponse(url="/login?error=rate_limited", status_code=302)
        clear_oauth_state_cookies(response)
        return response
    except DiscordOAuthError as exc:
        logger.warning("OAuth callback failed: %s", exc.detail)
        response = RedirectResponse(url="/login?error=oauth_failed", status_code=302)
        clear_oauth_state_cookies(response)
        return response

    user_id = int(user_data["id"])
    username = str(user_data.get("username") or user_id)
    global_name = user_data.get("global_name")
    avatar_hash = user_data.get("avatar")

    now = db.utc_now_naive()
    token_expires_at = now + timedelta(seconds=expires_in)
    expires_at = now + timedelta(seconds=SESSION_TTL_SECONDS)

    raw_session_id = generate_token(32)
    session_hash = hash_session_token(raw_session_id)
    csrf_token = derive_csrf_token(session_hash)

    access_token_enc = encrypt_token(access_token)
    refresh_token_enc = encrypt_token(refresh_token) if refresh_token else None

    await asyncio.to_thread(
        web_session_model.create_session,
        session_id_hash=session_hash,
        user_id=user_id,
        username=username,
        global_name=global_name,
        avatar_hash=avatar_hash,
        access_token_enc=access_token_enc,
        refresh_token_enc=refresh_token_enc,
        token_expires_at=token_expires_at,
        expires_at=expires_at,
    )
    register_active_session(session_hash, expires_at)
    user_guild_cache.invalidate(user_id)

    response = RedirectResponse(url=next_path, status_code=302)
    clear_oauth_state_cookies(response)
    set_session_cookies(response, session_id=raw_session_id, csrf_token=csrf_token)
    return response


@router.post("/logout")
async def oauth_logout(user: AuthenticatedUser = Depends(require_mutation_guard)) -> JSONResponse:
    await asyncio.to_thread(web_session_model.delete_session, user.session_id_hash)
    revoke_active_session(user.session_id_hash)
    user_guild_cache.invalidate(user.user_id)
    response = JSONResponse({"ok": True})
    clear_session_cookies(response)
    return response


@router.get("/me", response_model=AuthMeResponse, dependencies=[Depends(check_auth_me_rate_limit)])
async def auth_me(request: Request, user: AuthenticatedUser = Depends(get_current_user)) -> AuthMeResponse:
    bot_name: Optional[str] = None
    bot_avatar_url: Optional[str] = None
    runtime = getattr(request.app.state, "runtime", None)
    bot_user = getattr(getattr(runtime, "bot", None), "user", None)
    if bot_user is not None:
        bot_name = getattr(bot_user, "display_name", None) or getattr(bot_user, "name", None)
        display_avatar = getattr(bot_user, "display_avatar", None)
        if display_avatar is not None:
            try:
                bot_avatar_url = str(display_avatar.with_size(128).url)
            except Exception:
                bot_avatar_url = str(getattr(display_avatar, "url", "")) or None

    return AuthMeResponse(
        user_id=user.user_id,
        username=user.username,
        global_name=user.global_name,
        avatar_url=build_discord_avatar_url(user.user_id, user.avatar_hash),
        bot_name=bot_name,
        bot_avatar_url=bot_avatar_url,
        is_developer=user.is_developer,
        invite_url=build_bot_invite_url(),
    )
