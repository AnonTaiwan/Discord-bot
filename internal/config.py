import os
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, ConfigDict, Field

PLACEHOLDER_SESSION_SECRETS: frozenset[str] = frozenset(
    {
        "REPLACE_WITH_AT_LEAST_32_CHARS_RANDOM_SECRET",
    }
)


class _ConfigSection(BaseModel):
    model_config = ConfigDict(extra="ignore")


class DiscordConfig(_ConfigSection):
    token: str = ""
    client_id: str = ""
    client_secret: str = ""
    developer_ids: list[int] = Field(default_factory=list)


class DatabaseConfig(_ConfigSection):
    filename: str = "sqlite.db"


class GoogleConfig(_ConfigSection):
    google_client_id: str = ""
    google_client_secret: str = ""
    google_refresh_token: str = ""


class WebConfig(_ConfigSection):
    enabled: bool = True
    host: str = "127.0.0.1"
    port: int = 8000
    public_base_url: str = "http://localhost:8000"
    session_secret: str = ""
    cookie_secure: bool = True
    trusted_proxy_ips: str = "127.0.0.1"
    auth_rate_limit: int = 10
    auth_rate_window_seconds: int = 60
    mutation_rate_limit: int = 60
    mutation_rate_window_seconds: int = 60


class Config(_ConfigSection):
    discord: DiscordConfig = Field(default_factory=DiscordConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    google: GoogleConfig = Field(default_factory=GoogleConfig)
    web: WebConfig = Field(default_factory=WebConfig)


def is_valid_session_secret(secret: Optional[str]) -> bool:
    """Return True iff `secret` is at least 32 non-whitespace chars and not a placeholder."""
    if not isinstance(secret, str):
        return False
    stripped = secret.strip()
    if len(stripped) < 32:
        return False
    if stripped in PLACEHOLDER_SESSION_SECRETS:
        return False
    return True


def validate_web_config(cfg: Optional[Config] = None) -> list[str]:
    """Validate web dashboard startup configuration and return a list of error messages.

    Returns an empty list when `web.enabled` is False or all security checks pass.
    """
    target = cfg if cfg is not None else CONFIG
    errors: list[str] = []
    if not target.web.enabled:
        return errors

    if not is_valid_session_secret(target.web.session_secret):
        errors.append("web.session_secret is missing, shorter than 32 characters, or uses a placeholder value")

    if not (target.discord.client_id or "").strip() or not (target.discord.client_secret or "").strip():
        errors.append("discord.client_id and discord.client_secret are required")

    base_url = (target.web.public_base_url or "").strip().lower()
    if base_url.startswith("https://") and not target.web.cookie_secure:
        errors.append("web.cookie_secure must be true when web.public_base_url uses https://")

    trusted_proxies = (target.web.trusted_proxy_ips or "").strip()
    proxy_entries = [part.strip() for part in trusted_proxies.split(",") if part.strip()]
    if "*" in proxy_entries:
        errors.append("web.trusted_proxy_ips must not contain wildcard '*'")

    return errors


def _config_path() -> Path:
    return Path(__file__).resolve().parent.parent / "config" / "config.yaml"


def _load_yaml_config(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as file:
        raw_cfg = yaml.safe_load(file) or {}
    if not isinstance(raw_cfg, dict):
        return {}
    # Normalize any null section headers (e.g. `web:` with no keys) to empty dicts
    normalized: dict[str, Any] = {}
    for key, value in raw_cfg.items():
        if value is None and key in {"discord", "database", "google", "web"}:
            normalized[key] = {}
        else:
            normalized[key] = value
    # Coerce string/int types safely for optional fields that YAML may parse differently
    discord_sec = normalized.get("discord")
    if isinstance(discord_sec, dict):
        if discord_sec.get("client_id") is not None:
            discord_sec["client_id"] = str(discord_sec["client_id"])
        if discord_sec.get("client_secret") is not None:
            discord_sec["client_secret"] = str(discord_sec["client_secret"])
        if discord_sec.get("developer_ids") is None:
            discord_sec["developer_ids"] = []
    return normalized


def load_config() -> Config:
    raw_cfg = _load_yaml_config(_config_path())
    return Config.model_validate(raw_cfg)


def _save_yaml_config(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as file:
        yaml.safe_dump(data, file, sort_keys=False, allow_unicode=True)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def save_config(cfg: Config) -> None:
    path = _config_path()
    data = cfg.model_dump(mode="python")

    out = {
        "discord": data.get("discord", {}),
        "database": data.get("database", {}),
        "google": data.get("google", {}),
        "web": data.get("web", {}),
    }

    _save_yaml_config(path, out)

    global CONFIG
    CONFIG = cfg


CONFIG = load_config()
