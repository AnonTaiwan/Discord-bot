import base64
import functools
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import Response

from internal.config import CONFIG, is_valid_session_secret
from internal.security import DiscordPermissionBit

SESSION_COOKIE_NAME = "session_id"
CSRF_COOKIE_NAME = "csrf_token"
OAUTH_STATE_COOKIE_NAME = "oauth_state"
OAUTH_NEXT_COOKIE_NAME = "oauth_next"

SESSION_TTL_SECONDS = int(timedelta(days=7).total_seconds())
OAUTH_STATE_TTL_SECONDS = int(timedelta(minutes=5).total_seconds())
ACTIVE_SESSION_CACHE_TTL_SECONDS = 300.0
REVOKED_SESSION_CACHE_TTL_SECONDS = 60.0
MAX_ACTIVE_SESSION_CACHE_SIZE = 4096

_session_cache_lock = threading.Lock()
_active_session_cache: dict[str, float] = {}
_revoked_session_cache: dict[str, float] = {}

_HKDF_SALT = b"anontaiwan-discord-bot-web-session-v1"
_HKDF_INFO_TOKEN = b"fernet-oauth-token-encryption"
_HKDF_INFO_OAUTH_STATE = b"fernet-oauth-state-cookie-v1"
_CSRF_HMAC_DOMAIN = b"anontaiwan-discord-bot-csrf-v1"

# Least-privilege bot permission bitmask covering all active cogs (no ADMINISTRATOR).
BOT_INVITE_PERMISSIONS = int(
    DiscordPermissionBit.KICK_MEMBERS
    | DiscordPermissionBit.MANAGE_CHANNELS
    | DiscordPermissionBit.VIEW_CHANNEL
    | DiscordPermissionBit.SEND_MESSAGES
    | DiscordPermissionBit.MANAGE_MESSAGES
    | DiscordPermissionBit.EMBED_LINKS
    | DiscordPermissionBit.ATTACH_FILES
    | DiscordPermissionBit.READ_MESSAGE_HISTORY
    | DiscordPermissionBit.CONNECT
    | DiscordPermissionBit.SPEAK
    | DiscordPermissionBit.MOVE_MEMBERS
    | DiscordPermissionBit.MANAGE_ROLES
    | DiscordPermissionBit.MANAGE_WEBHOOKS
    | DiscordPermissionBit.MODERATE_MEMBERS
)

__all__ = [
    "SESSION_COOKIE_NAME",
    "CSRF_COOKIE_NAME",
    "OAUTH_STATE_COOKIE_NAME",
    "OAUTH_NEXT_COOKIE_NAME",
    "SESSION_TTL_SECONDS",
    "OAUTH_STATE_TTL_SECONDS",
    "BOT_INVITE_PERMISSIONS",
    "InvalidToken",
    "generate_token",
    "derive_pkce_challenge",
    "hash_session_token",
    "register_active_session",
    "revoke_active_session",
    "is_active_session_cached",
    "is_session_revoked_cached",
    "clear_active_session_cache",
    "derive_csrf_token",
    "constant_time_equals",
    "normalize_origin",
    "encrypt_token",
    "decrypt_token",
    "encode_oauth_state_cookie",
    "decode_oauth_state_cookie",
    "validate_next_path",
    "set_oauth_state_cookies",
    "clear_oauth_state_cookies",
    "set_session_cookies",
    "clear_session_cookies",
    "build_discord_avatar_url",
    "build_discord_guild_icon_url",
    "build_bot_invite_url",
]


def generate_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def derive_pkce_challenge(code_verifier: str) -> str:
    """Compute an RFC 7636 S256 PKCE code_challenge from a code_verifier."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def hash_session_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _remaining_ttl_seconds(expires_at: datetime) -> float:
    if expires_at.tzinfo is None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
    else:
        now = datetime.now(timezone.utc)
        expires_at = expires_at.astimezone(timezone.utc)
    return (expires_at - now).total_seconds()


def _evict_expired_or_oldest(cache: dict[str, float], now_mono: float, max_size: int) -> None:
    expired = [k for k, exp in cache.items() if exp <= now_mono]
    for k in expired:
        cache.pop(k, None)
    while len(cache) >= max_size:
        oldest = next(iter(cache))
        cache.pop(oldest, None)


def register_active_session(token_hash: str, expires_at: datetime) -> None:
    """Record a validated session hash in the bounded in-memory TTL cache."""
    if not token_hash:
        return
    remaining = _remaining_ttl_seconds(expires_at)
    with _session_cache_lock:
        _revoked_session_cache.pop(token_hash, None)
        if remaining <= 0:
            _active_session_cache.pop(token_hash, None)
            return
        now_mono = time.monotonic()
        if len(_active_session_cache) >= MAX_ACTIVE_SESSION_CACHE_SIZE and token_hash not in _active_session_cache:
            _evict_expired_or_oldest(_active_session_cache, now_mono, MAX_ACTIVE_SESSION_CACHE_SIZE)
        ttl = min(remaining, ACTIVE_SESSION_CACHE_TTL_SECONDS)
        _active_session_cache[token_hash] = now_mono + ttl


def revoke_active_session(token_hash: str) -> None:
    """Remove a session hash from the active cache and briefly negative-cache its revocation."""
    if not token_hash:
        return
    now_mono = time.monotonic()
    with _session_cache_lock:
        _active_session_cache.pop(token_hash, None)
        if len(_revoked_session_cache) >= MAX_ACTIVE_SESSION_CACHE_SIZE and token_hash not in _revoked_session_cache:
            _evict_expired_or_oldest(_revoked_session_cache, now_mono, MAX_ACTIVE_SESSION_CACHE_SIZE)
        _revoked_session_cache[token_hash] = now_mono + REVOKED_SESSION_CACHE_TTL_SECONDS


def is_active_session_cached(token_hash: str) -> bool:
    """Return True if `token_hash` has a non-expired entry in the active-session cache."""
    if not token_hash:
        return False
    now_mono = time.monotonic()
    with _session_cache_lock:
        exp = _active_session_cache.get(token_hash)
        if exp is None:
            return False
        if exp <= now_mono:
            _active_session_cache.pop(token_hash, None)
            return False
        return True


def is_session_revoked_cached(token_hash: str) -> bool:
    """Return True if `token_hash` was recently observed missing, expired, or logged out."""
    if not token_hash:
        return False
    now_mono = time.monotonic()
    with _session_cache_lock:
        exp = _revoked_session_cache.get(token_hash)
        if exp is None:
            return False
        if exp <= now_mono:
            _revoked_session_cache.pop(token_hash, None)
            return False
        return True


def clear_active_session_cache() -> None:
    """Clear both active and revoked in-memory session caches."""
    with _session_cache_lock:
        _active_session_cache.clear()
        _revoked_session_cache.clear()


def derive_csrf_token(session_id_hash: str) -> str:
    """Derive a session-bound CSRF token via HMAC-SHA256 using web.session_secret."""
    secret = CONFIG.web.session_secret
    if not is_valid_session_secret(secret):
        raise ValueError("web.session_secret must be a valid non-placeholder secret of at least 32 characters")
    if not session_id_hash:
        raise ValueError("session_id_hash must not be empty")
    mac = hmac.new(
        secret.encode("utf-8"),
        _CSRF_HMAC_DOMAIN + b":" + session_id_hash.encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def constant_time_equals(left: Optional[str], right: Optional[str]) -> bool:
    if not left or not right:
        return False
    return hmac.compare_digest(left, right)


def normalize_origin(url: str) -> Optional[tuple[str, str, int]]:
    try:
        parsed = urlsplit(url.strip())
        scheme = parsed.scheme.lower()
        host = (parsed.hostname or "").lower()
        if scheme not in ("http", "https") or not host:
            return None
        port = parsed.port
    except ValueError:
        return None
    if port is None:
        port = 443 if scheme == "https" else 80
    return (scheme, host, port)


@functools.lru_cache(maxsize=8)
def _derive_fernet(secret: str, info: bytes = _HKDF_INFO_TOKEN) -> Fernet:
    if not is_valid_session_secret(secret):
        raise ValueError("web.session_secret must be a valid non-placeholder secret of at least 32 characters")
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=info,
    )
    key = base64.urlsafe_b64encode(hkdf.derive(secret.encode("utf-8")))
    return Fernet(key)


def encrypt_token(plaintext: str) -> str:
    fernet = _derive_fernet(CONFIG.web.session_secret, _HKDF_INFO_TOKEN)
    return fernet.encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_token(ciphertext: str) -> str:
    fernet = _derive_fernet(CONFIG.web.session_secret, _HKDF_INFO_TOKEN)
    return fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")


def encode_oauth_state_cookie(state: str, code_verifier: str) -> str:
    """Sign and encrypt OAuth2 state + PKCE code_verifier using a dedicated HKDF key."""
    fernet = _derive_fernet(CONFIG.web.session_secret, _HKDF_INFO_OAUTH_STATE)
    payload = json.dumps({"state": state, "code_verifier": code_verifier}, separators=(",", ":"))
    return fernet.encrypt(payload.encode("utf-8")).decode("ascii")


def decode_oauth_state_cookie(cookie_value: Optional[str]) -> Optional[tuple[str, str]]:
    """Verify, decrypt, and validate TTL on the signed OAuth2 state + PKCE cookie."""
    if not cookie_value:
        return None
    try:
        fernet = _derive_fernet(CONFIG.web.session_secret, _HKDF_INFO_OAUTH_STATE)
        raw = fernet.decrypt(cookie_value.encode("ascii"), ttl=OAUTH_STATE_TTL_SECONDS).decode("utf-8")
        data = json.loads(raw)
    except (InvalidToken, ValueError, TypeError, UnicodeEncodeError, UnicodeDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    state = data.get("state")
    code_verifier = data.get("code_verifier")
    if not isinstance(state, str) or not state:
        return None
    if not isinstance(code_verifier, str) or not code_verifier:
        return None
    return state, code_verifier


def validate_next_path(next_path: Optional[str], default: str = "/dashboard") -> str:
    """Allow only safe relative paths (prevent open redirects)."""
    if not next_path:
        return default
    if "\\" in next_path or any(ord(ch) < 32 for ch in next_path):
        return default
    if not next_path.startswith("/") or next_path.startswith("//") or next_path.startswith("/\\"):
        return default
    parsed = urlsplit(next_path)
    if parsed.scheme or parsed.netloc:
        return default
    if not parsed.path.startswith("/") or parsed.path.startswith("//"):
        return default
    return next_path


def set_oauth_state_cookies(response: Response, state: str, next_path: str, code_verifier: str) -> None:
    secure = bool(CONFIG.web.cookie_secure)
    signed_state = encode_oauth_state_cookie(state=state, code_verifier=code_verifier)
    response.set_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        value=signed_state,
        max_age=OAUTH_STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    response.set_cookie(
        key=OAUTH_NEXT_COOKIE_NAME,
        value=next_path,
        max_age=OAUTH_STATE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_oauth_state_cookies(response: Response) -> None:
    secure = bool(CONFIG.web.cookie_secure)
    response.delete_cookie(
        key=OAUTH_STATE_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=OAUTH_NEXT_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )


def set_session_cookies(response: Response, session_id: str, csrf_token: str) -> None:
    secure = bool(CONFIG.web.cookie_secure)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=SESSION_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path="/",
    )
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=SESSION_TTL_SECONDS,
        httponly=False,
        samesite="lax",
        secure=secure,
        path="/",
    )


def clear_session_cookies(response: Response) -> None:
    secure = bool(CONFIG.web.cookie_secure)
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        secure=secure,
        httponly=False,
        samesite="lax",
    )


def build_discord_avatar_url(user_id: int, avatar_hash: Optional[str]) -> Optional[str]:
    if not avatar_hash:
        return None
    ext = "gif" if avatar_hash.startswith("a_") else "png"
    return f"https://cdn.discordapp.com/avatars/{user_id}/{avatar_hash}.{ext}?size=128"


def build_discord_guild_icon_url(guild_id: int, icon_hash: Optional[str]) -> Optional[str]:
    if not icon_hash:
        return None
    ext = "gif" if icon_hash.startswith("a_") else "png"
    return f"https://cdn.discordapp.com/icons/{guild_id}/{icon_hash}.{ext}?size=128"


def build_bot_invite_url() -> Optional[str]:
    client_id = (CONFIG.discord.client_id or "").strip()
    if not client_id:
        return None
    return (
        f"https://discord.com/oauth2/authorize?client_id={client_id}&permissions={BOT_INVITE_PERMISSIONS}&scope=bot%20applications.commands"
    )
