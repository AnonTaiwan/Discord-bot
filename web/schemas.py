import base64
import binascii
from typing import Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from internal.module_schemas import OptionalSnowflake, Snowflake

MAX_ENRICH_PERSONAS = 20
MAX_ENRICH_AVATAR_B64_LEN = 512 * 1024  # 512 KB base64 payload cap
MAX_ENRICH_CUSTOM_MESSAGE_LEN = 1900


def _is_supported_image_bytes(raw: bytes) -> bool:
    if len(raw) < 4:
        return False
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return True
    if raw.startswith(b"\xff\xd8\xff"):
        return True
    if raw.startswith((b"GIF87a", b"GIF89a")):
        return True
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return True
    return False


# ---------------------------------------------------------------------------
# FastAPI Request & Response DTOs
# ---------------------------------------------------------------------------


class AuthMeResponse(BaseModel):
    user_id: Snowflake
    username: str
    global_name: Optional[str] = None
    avatar_url: Optional[str] = None
    bot_name: Optional[str] = None
    bot_avatar_url: Optional[str] = None
    is_developer: bool
    invite_url: Optional[str] = None


class GuildSummary(BaseModel):
    guild_id: Snowflake
    name: str
    icon_url: Optional[str] = None
    bot_present: bool
    member_count: Optional[int] = None
    enabled_module_count: int = 0
    is_developer_view: bool = False


class GuildListResponse(BaseModel):
    guilds: list[GuildSummary]


class GuildCoreConfigFields(BaseModel):
    timezone: str = "Asia/Taipei"
    bot_playground_channel_id: OptionalSnowflake = None
    admin_channel_id: OptionalSnowflake = None
    channel_log_channel_id: OptionalSnowflake = None
    worker_channel_id: OptionalSnowflake = None
    offtopic_channel_id: OptionalSnowflake = None
    test_channel_id: OptionalSnowflake = None
    tts_channel_id: OptionalSnowflake = None
    operator_role_ids: list[Snowflake] = Field(default_factory=list)
    worker_role_ids: list[Snowflake] = Field(default_factory=list)


class GuildCoreConfigUpdateRequest(GuildCoreConfigFields):
    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, tz_name: str) -> str:
        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError, ValueError) as exc:
            raise ValueError(f"無效的時區名稱：{tz_name}") from exc
        return tz_name


class GuildCoreConfigDTO(GuildCoreConfigFields):
    guild_id: Snowflake
    updated_at: Optional[str] = None
    updated_by: OptionalSnowflake = None


class ModuleStatusDTO(BaseModel):
    module_key: str
    display_name: str
    description: str
    category: str
    is_global_dev_only: bool = False
    enabled: bool = False
    config: dict[str, Any] = Field(default_factory=dict)
    updated_at: Optional[str] = None
    updated_by: OptionalSnowflake = None


class GuildModulesResponse(BaseModel):
    modules: list[ModuleStatusDTO]


class ModuleUpdateRequest(BaseModel):
    enabled: bool
    config: dict[str, Any] = Field(default_factory=dict)


class BulkModuleToggleRequest(BaseModel):
    enabled: bool
    module_keys: Optional[list[str]] = Field(default=None, max_length=50)


class BulkModuleToggleResponse(BaseModel):
    updated_keys: list[str]
    skipped_keys: list[str]
    modules: list[ModuleStatusDTO]


class GuildOverviewResponse(BaseModel):
    guild_id: Snowflake
    name: str
    icon_url: Optional[str] = None
    bot_present: bool
    member_count: Optional[int] = None
    enabled_module_count: int
    total_module_count: int
    core_config: GuildCoreConfigDTO
    modules: list[ModuleStatusDTO]


class DiscordChannelDTO(BaseModel):
    id: Snowflake
    name: str
    category: Optional[str] = None
    position: int = 0


class DiscordRoleDTO(BaseModel):
    id: Snowflake
    name: str
    color: str = "#000000"
    position: int = 0
    managed: bool = False


class DiscordEmojiDTO(BaseModel):
    id: Snowflake
    name: str
    animated: bool = False
    url: str


class DiscordStickerDTO(BaseModel):
    id: Snowflake
    name: str
    url: str


class GuildResourcesResponse(BaseModel):
    text_channels: list[DiscordChannelDTO] = Field(default_factory=list)
    voice_channels: list[DiscordChannelDTO] = Field(default_factory=list)
    roles: list[DiscordRoleDTO] = Field(default_factory=list)
    emojis: list[DiscordEmojiDTO] = Field(default_factory=list)
    stickers: list[DiscordStickerDTO] = Field(default_factory=list)
    static_files: list[str] = Field(default_factory=list)
    omikuji_files: list[str] = Field(default_factory=list)


class EnrichPersonaDTO(BaseModel):
    id: Optional[int] = None
    name: str = Field(min_length=1, max_length=80)
    avatar_b64: Optional[str] = None
    custom_messages: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("name", mode="before")
    @classmethod
    def _strip_name(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip()
        return value

    @field_validator("avatar_b64")
    @classmethod
    def _validate_avatar_b64(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.lower().startswith("data:"):
            raise ValueError("頭像欄位僅接受純 Base64 字串，不可包含 data: URI 前綴")
        if len(cleaned) > MAX_ENRICH_AVATAR_B64_LEN:
            raise ValueError("頭像 Base64 編碼大小不可超過 512 KB")
        try:
            raw = base64.b64decode(cleaned, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("無效的頭像 Base64 編碼") from exc
        if not _is_supported_image_bytes(raw):
            raise ValueError("頭像僅支援 PNG、JPEG、GIF 或 WebP 圖片格式")
        return cleaned

    @field_validator("custom_messages")
    @classmethod
    def _validate_custom_messages(cls, items: list[str]) -> list[str]:
        for msg in items:
            if len(msg) > MAX_ENRICH_CUSTOM_MESSAGE_LEN:
                raise ValueError(f"自訂語錄單則訊息不可超過 {MAX_ENRICH_CUSTOM_MESSAGE_LEN} 字元")
        return items


def _validate_unique_persona_names(personas: Optional[list[EnrichPersonaDTO]]) -> Optional[list[EnrichPersonaDTO]]:
    if not personas:
        return personas
    seen: set[str] = set()
    for p in personas:
        if p.name in seen:
            raise ValueError(f"同一個成員檔案不可包含重複的分身名稱「{p.name}」")
        seen.add(p.name)
    return personas


class EnrichProfileCreateRequest(BaseModel):
    user_id: Snowflake
    gender: str = Field(default="Male", min_length=1, max_length=32)
    status: bool = True
    online_remind: bool = False
    personas: list[EnrichPersonaDTO] = Field(default_factory=list, max_length=MAX_ENRICH_PERSONAS)

    @field_validator("personas")
    @classmethod
    def _unique_persona_names(cls, personas: list[EnrichPersonaDTO]) -> list[EnrichPersonaDTO]:
        return _validate_unique_persona_names(personas) or []


class EnrichProfileUpdateRequest(BaseModel):
    gender: Optional[str] = Field(default=None, min_length=1, max_length=32)
    status: Optional[bool] = None
    online_remind: Optional[bool] = None
    personas: Optional[list[EnrichPersonaDTO]] = Field(default=None, max_length=MAX_ENRICH_PERSONAS)

    @field_validator("personas")
    @classmethod
    def _unique_persona_names(cls, personas: Optional[list[EnrichPersonaDTO]]) -> Optional[list[EnrichPersonaDTO]]:
        return _validate_unique_persona_names(personas)


class EnrichPersonaReadDTO(BaseModel):
    """Permissive response DTO so legacy/malformed DB rows never 500 GET /enrich/profiles."""

    id: Optional[int] = None
    name: str = ""
    avatar_b64: Optional[str] = None
    custom_messages: list[str] = Field(default_factory=list)


class DiscordUserDTO(BaseModel):
    id: Snowflake
    username: Optional[str] = None
    display_name: Optional[str] = None
    avatar_url: Optional[str] = None
    in_guild: bool = False


class EnrichProfileReadDTO(BaseModel):
    id: int
    guild_id: Snowflake
    user_id: Snowflake
    user: Optional[DiscordUserDTO] = None
    gender: str = ""
    status: bool = True
    online_remind: bool = False
    personas: list[EnrichPersonaReadDTO] = Field(default_factory=list)


class EnrichProfileReadListResponse(BaseModel):
    profiles: list[EnrichProfileReadDTO]


class LottoPoolResponse(BaseModel):
    user_ids: list[Snowflake]
    users: list[DiscordUserDTO] = Field(default_factory=list)


class LottoAddUserRequest(BaseModel):
    user_id: Snowflake


class ScheduledMessageDTO(BaseModel):
    id: int
    guild_id: Snowflake
    channel_id: Snowflake
    message: str
    scheduled_at: str


class ScheduledMessageCreateRequest(BaseModel):
    channel_id: Snowflake
    message: str = Field(..., min_length=1, max_length=2000)
    scheduled_at: str = Field(..., min_length=1, max_length=64)


class ScheduledMessageListResponse(BaseModel):
    items: list[ScheduledMessageDTO]


class CommandLogDTO(BaseModel):
    id: int
    guild_id: OptionalSnowflake = None
    time: str
    user_name: str
    user_id: OptionalSnowflake = None
    command_content: str


class CommandLogListResponse(BaseModel):
    items: list[CommandLogDTO]
    total: int
    limit: int
    offset: int


class AdminStatusResponse(BaseModel):
    bot_ready: bool
    latency_ms: Optional[float] = None
    uptime_seconds: float
    guild_count: int
    loaded_cogs: list[str]
    active_recordings: list[Snowflake] = Field(default_factory=list)


class AdminActionResponse(BaseModel):
    ok: bool
    message: str


class AdminCogItem(BaseModel):
    name: str
    loaded: bool


class AdminCogsResponse(BaseModel):
    cogs: list[AdminCogItem]
