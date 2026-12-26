import base64
import functools
import ipaddress
import logging
import re
import socket
from collections.abc import Collection
from enum import IntFlag, StrEnum
from pathlib import Path
from typing import Optional
from urllib.parse import SplitResult, urlsplit, urlunsplit

from internal.config import CONFIG, is_valid_session_secret

logger = logging.getLogger(__name__)


class DiscordPermission(StrEnum):
    """Discord permission attribute names matching `discord.Permissions`."""

    ADMINISTRATOR = "administrator"
    MANAGE_GUILD = "manage_guild"
    MANAGE_ROLES = "manage_roles"
    MANAGE_CHANNELS = "manage_channels"
    MANAGE_WEBHOOKS = "manage_webhooks"
    VIEW_CHANNEL = "view_channel"
    SEND_MESSAGES = "send_messages"
    BAN_MEMBERS = "ban_members"
    KICK_MEMBERS = "kick_members"
    MODERATE_MEMBERS = "moderate_members"
    MENTION_EVERYONE = "mention_everyone"


class DiscordPermissionBit(IntFlag):
    """Discord HTTP/OAuth2 permission bitflags."""

    KICK_MEMBERS = 1 << 1
    ADMINISTRATOR = 1 << 3
    MANAGE_CHANNELS = 1 << 4
    MANAGE_GUILD = 1 << 5
    VIEW_CHANNEL = 1 << 10
    SEND_MESSAGES = 1 << 11
    MANAGE_MESSAGES = 1 << 13
    EMBED_LINKS = 1 << 14
    ATTACH_FILES = 1 << 15
    READ_MESSAGE_HISTORY = 1 << 16
    CONNECT = 1 << 20
    SPEAK = 1 << 21
    MOVE_MEMBERS = 1 << 24
    MANAGE_ROLES = 1 << 28
    MANAGE_WEBHOOKS = 1 << 29
    MODERATE_MEMBERS = 1 << 40


SAFE_BASENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")
_RFC1123_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
ALLOWED_STATIC_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp"})
PRIVILEGED_ROLE_PERMISSIONS: tuple[DiscordPermission, ...] = (
    DiscordPermission.ADMINISTRATOR,
    DiscordPermission.MANAGE_GUILD,
    DiscordPermission.MANAGE_ROLES,
    DiscordPermission.MANAGE_CHANNELS,
    DiscordPermission.MANAGE_WEBHOOKS,
    DiscordPermission.BAN_MEMBERS,
    DiscordPermission.KICK_MEMBERS,
    DiscordPermission.MODERATE_MEMBERS,
    DiscordPermission.MENTION_EVERYONE,
)
CHANNEL_PERM_VIEW: tuple[DiscordPermission, ...] = (DiscordPermission.VIEW_CHANNEL,)
CHANNEL_PERM_POST: tuple[DiscordPermission, ...] = (
    DiscordPermission.VIEW_CHANNEL,
    DiscordPermission.SEND_MESSAGES,
)
CHANNEL_PERM_MANAGE: tuple[DiscordPermission, ...] = (
    DiscordPermission.VIEW_CHANNEL,
    DiscordPermission.MANAGE_CHANNELS,
)
CHANNEL_PERM_WEBHOOK_MANAGE: tuple[DiscordPermission, ...] = (
    DiscordPermission.VIEW_CHANNEL,
    DiscordPermission.MANAGE_WEBHOOKS,
)
CHANNEL_PERM_WEBHOOK_POST: tuple[DiscordPermission, ...] = (
    DiscordPermission.VIEW_CHANNEL,
    DiscordPermission.SEND_MESSAGES,
    DiscordPermission.MANAGE_WEBHOOKS,
)

_WEBHOOK_HKDF_SALT = b"anontaiwan-discord-bot-webhook-token-v1"
_WEBHOOK_HKDF_INFO = b"fernet-webhook-token-encryption"
_WEBHOOK_ENC_PREFIX = "enc:v1:"


def validate_static_basename(
    name: str,
    base_dir: Path,
    *,
    allowed_extensions: Optional[Collection[str]] = ALLOWED_STATIC_IMAGE_EXTENSIONS,
) -> Path:
    """Validate a filename as a strict basename inside `base_dir` (no path traversal)."""
    if not isinstance(name, str) or not name:
        raise ValueError("檔案名稱不可為空")
    if name in {".", ".."} or ".." in name or "/" in name or "\\" in name:
        raise ValueError("檔案名稱不可包含路徑分隔符或相對路徑")
    if not SAFE_BASENAME_RE.fullmatch(name):
        raise ValueError("檔案名稱僅允許英數字、底線、連字號與點號")

    if allowed_extensions is not None:
        suffix = Path(name).suffix.lower()
        if suffix not in allowed_extensions:
            raise ValueError("檔案副檔名不在允許的圖片格式清單中（僅支援 PNG、JPG、JPEG、GIF、WebP）")

    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / name).resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise ValueError("檔案路徑超出允許的靜態資源目錄")
    return resolved_target


@functools.lru_cache(maxsize=4)
def _derive_webhook_fernet(secret: str):
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_WEBHOOK_HKDF_SALT,
        info=_WEBHOOK_HKDF_INFO,
    )
    key = base64.urlsafe_b64encode(hkdf.derive(secret.encode("utf-8")))
    return Fernet(key)


def encrypt_webhook_token(token: str) -> str:
    """Encrypt a Discord webhook token at rest using an HKDF-derived Fernet key.

    Falls back to plaintext when no valid `web.session_secret` is configured.
    """
    if not token or token.startswith(_WEBHOOK_ENC_PREFIX):
        return token
    secret = CONFIG.web.session_secret
    if not is_valid_session_secret(secret):
        return token
    fernet = _derive_webhook_fernet(secret)
    ciphertext = fernet.encrypt(token.encode("utf-8")).decode("ascii")
    return f"{_WEBHOOK_ENC_PREFIX}{ciphertext}"


def decrypt_webhook_token(stored: str) -> str:
    """Decrypt a stored webhook token, gracefully falling back to legacy plaintext rows."""
    if not stored:
        return stored
    if not stored.startswith(_WEBHOOK_ENC_PREFIX):
        return stored
    secret = CONFIG.web.session_secret
    if not is_valid_session_secret(secret):
        logger.warning("Encrypted webhook token encountered without a valid web.session_secret")
        return ""
    payload = stored[len(_WEBHOOK_ENC_PREFIX) :]
    try:
        from cryptography.fernet import InvalidToken

        fernet = _derive_webhook_fernet(secret)
        return fernet.decrypt(payload.encode("ascii")).decode("utf-8")
    except InvalidToken:
        logger.warning("Failed to decrypt stored webhook token (session_secret may have rotated)")
        return ""
    except (ValueError, TypeError, UnicodeEncodeError, UnicodeDecodeError) as exc:
        logger.warning("Invalid encrypted webhook token payload: %s", exc)
        return ""


def _assert_public_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    targets = [ip]
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        targets.append(ip.ipv4_mapped)
    for addr in targets:
        if (
            not addr.is_global
            or addr.is_private
            or addr.is_loopback
            or addr.is_link_local
            or addr.is_multicast
            or addr.is_reserved
            or addr.is_unspecified
        ):
            raise ValueError(f"不允許連線至非公開網路位址：{ip_str}")


def _canonicalize_http_url(parsed: SplitResult, host: str, explicit_port: Optional[int]) -> str:
    canonical_netloc = f"{host}:{explicit_port}" if explicit_port is not None else host
    return urlunsplit((parsed.scheme.lower(), canonical_netloc, parsed.path, parsed.query, parsed.fragment))


def _try_public_ip_url(parsed: SplitResult, host: str, explicit_port: Optional[int]) -> Optional[str]:
    """If `host` is a literal IP address, validate it is globally routable and return its canonical URL."""
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        return None
    _assert_public_ip(host)
    host_part = f"[{ip_obj.compressed}]" if ip_obj.version == 6 else ip_obj.compressed
    return _canonicalize_http_url(parsed, host_part, explicit_port)


def _resolve_pinned_ips(ascii_host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(ascii_host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"無法解析主機名稱：{ascii_host}") from exc
    if not infos:
        raise ValueError(f"主機名稱未解析到任何位址：{ascii_host}")

    pinned_ips: list[str] = []
    seen_ips: set[str] = set()
    for info in infos:
        sockaddr = info[4]
        if sockaddr:
            ip_str = str(sockaddr[0])
            _assert_public_ip(ip_str)
            if ip_str not in seen_ips:
                seen_ips.add(ip_str)
                pinned_ips.append(f"[{ip_str}]" if ":" in ip_str else ip_str)
    if not pinned_ips:
        raise ValueError(f"主機名稱未解析到任何有效位址：{ascii_host}")
    return pinned_ips


def resolve_public_http_url(url: str, resolve_dns: bool = True) -> tuple[str, list[str]]:
    """Validate an HTTP(S) URL against SSRF and return `(clean_url, curl_resolve_entries)`.

    When `resolve_dns=True` and the hostname is not an IP literal, resolves DNS once,
    verifies every returned address is globally routable, and returns libcurl
    `CURLOPT_RESOLVE` entries (`host:port:ip1,ip2`) so callers can pin the validated
    IPs and eliminate DNS-rebinding TOCTOU windows.
    """
    if not isinstance(url, str):
        raise ValueError("網址必須為字串")
    cleaned = url.strip()
    if not cleaned:
        raise ValueError("網址不可為空")
    if len(cleaned) > 2048:
        raise ValueError("網址長度不可超過 2048 字元")
    if "\\" in cleaned or any(ord(c) <= 0x20 or ord(c) == 0x7F for c in cleaned):
        raise ValueError("網址包含不允許的字元")

    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("網址僅支援 http 或 https 協定")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("網址不可包含使用者驗證資訊")
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("網址缺少有效的主機名稱")
    if hostname.endswith("."):
        raise ValueError("網址主機名稱不可包含結尾點號")
    if "%" in hostname:
        raise ValueError("網址主機名稱包含不允許的字元")
    try:
        explicit_port = parsed.port
    except ValueError as exc:
        raise ValueError("網址連接埠格式無效") from exc
    if explicit_port is not None and not (1 <= explicit_port <= 65535):
        raise ValueError("網址連接埠必須介於 1 到 65535 之間")

    lowered = hostname.lower()
    # Check literal IP before IDNA normalization (IPv6 literals contain colons).
    ip_url = _try_public_ip_url(parsed, lowered, explicit_port)
    if ip_url is not None:
        return ip_url, []

    try:
        ascii_host = lowered.encode("idna").decode("ascii").lower()
    except UnicodeError as exc:
        raise ValueError(f"無效的主機名稱：{hostname}") from exc
    if not ascii_host or ascii_host.endswith("."):
        raise ValueError("網址主機名稱不可包含結尾點號")
    if ascii_host == "localhost" or ascii_host.endswith(".localhost") or ascii_host.endswith(".local") or ascii_host.endswith(".internal"):
        raise ValueError("不允許連線至本機或內部網域")

    # Re-check IP literal after IDNA normalization (e.g., fullwidth-dot IPv4).
    ip_url = _try_public_ip_url(parsed, ascii_host, explicit_port)
    if ip_url is not None:
        return ip_url, []

    # Reject octal, hex, integer, or shorthand IPv4 forms (e.g. 0177.0.0.1, 0x7f000001, 127.1)
    # that Python's ipaddress rejects but libcurl's ipv4_normalize parses before CURLOPT_RESOLVE.
    try:
        socket.inet_aton(ascii_host)
    except OSError:
        pass
    else:
        raise ValueError("不允許使用非標準格式的 IPv4 位址")
    labels = ascii_host.split(".")
    if len(ascii_host) > 253 or not labels or not all(_RFC1123_LABEL_RE.fullmatch(part) for part in labels):
        raise ValueError(f"無效的主機名稱：{hostname}")
    if all(part.isdigit() for part in labels):
        raise ValueError("不允許使用非標準格式的 IPv4 位址")

    canonical_url = _canonicalize_http_url(parsed, ascii_host, explicit_port)
    resolve_entries: list[str] = []
    if resolve_dns:
        port = explicit_port if explicit_port is not None else (443 if parsed.scheme == "https" else 80)
        pinned_ips = _resolve_pinned_ips(ascii_host, port)
        resolve_entries.append(f"{ascii_host}:{port}:{','.join(pinned_ips)}")

    return canonical_url, resolve_entries


def validate_public_http_url(url: str, resolve_dns: bool = True) -> str:
    """Validate an HTTP(S) URL against SSRF (scheme + hostname + resolved IP checks)."""
    cleaned, _ = resolve_public_http_url(url, resolve_dns=resolve_dns)
    return cleaned
