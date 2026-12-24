import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlparse

SAFE_BASENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def validate_static_basename(name: str, base_dir: Path) -> Path:
    """Validate a filename as a strict basename inside `base_dir` (no path traversal)."""
    if not isinstance(name, str) or not name:
        raise ValueError("檔案名稱不可為空")
    if name in {".", ".."} or ".." in name or "/" in name or "\\" in name:
        raise ValueError("檔案名稱不可包含路徑分隔符或相對路徑")
    if not SAFE_BASENAME_RE.fullmatch(name):
        raise ValueError("檔案名稱僅允許英數字、底線、連字號與點號")

    resolved_base = base_dir.resolve()
    resolved_target = (resolved_base / name).resolve()
    if not resolved_target.is_relative_to(resolved_base):
        raise ValueError("檔案路徑超出允許的靜態資源目錄")
    return resolved_target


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

    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("網址僅支援 http 或 https 協定")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("網址不可包含使用者驗證資訊")
    hostname = parsed.hostname
    if not hostname:
        raise ValueError("網址缺少有效的主機名稱")
    if hostname.endswith("."):
        raise ValueError("網址主機名稱不可包含結尾點號")
    try:
        explicit_port = parsed.port
    except ValueError as exc:
        raise ValueError("網址連接埠格式無效") from exc
    if explicit_port is not None and not (1 <= explicit_port <= 65535):
        raise ValueError("網址連接埠必須介於 1 到 65535 之間")
    lowered = hostname.lower()
    if lowered == "localhost" or lowered.endswith(".localhost") or lowered.endswith(".local") or lowered.endswith(".internal"):
        raise ValueError("不允許連線至本機或內部網域")

    # Check if hostname is a literal IP address
    try:
        _assert_public_ip(lowered)
        return cleaned, []
    except ValueError as exc:
        # Distinguish "not an IP literal" from "is a blocked IP literal"
        try:
            ipaddress.ip_address(lowered)
        except ValueError:
            pass
        else:
            raise exc

    resolve_entries: list[str] = []
    if resolve_dns:
        port = explicit_port if explicit_port is not None else (443 if parsed.scheme == "https" else 80)
        try:
            infos = socket.getaddrinfo(lowered, port, type=socket.SOCK_STREAM)
        except OSError as exc:
            raise ValueError(f"無法解析主機名稱：{lowered}") from exc
        if not infos:
            raise ValueError(f"主機名稱未解析到任何位址：{lowered}")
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
            raise ValueError(f"主機名稱未解析到任何有效位址：{lowered}")
        resolve_entries.append(f"{lowered}:{port}:{','.join(pinned_ips)}")

    return cleaned, resolve_entries


def validate_public_http_url(url: str, resolve_dns: bool = True) -> str:
    """Validate an HTTP(S) URL against SSRF (scheme + hostname + resolved IP checks)."""
    cleaned, _ = resolve_public_http_url(url, resolve_dns=resolve_dns)
    return cleaned
