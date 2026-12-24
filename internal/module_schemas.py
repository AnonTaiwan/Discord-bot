from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, PlainSerializer, ValidationInfo, field_validator, model_validator

from internal.security import (
    ALLOWED_STATIC_IMAGE_EXTENSIONS,  # noqa: F401
    SAFE_BASENAME_RE,  # noqa: F401
    resolve_public_http_url,  # noqa: F401
    validate_public_http_url,
    validate_static_basename,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
STATIC_DIR = ROOT_DIR / "static"
OMIKUJI_STATIC_DIR = STATIC_DIR / "omikuji"

MAX_HEALTH_ENDPOINTS = 10
MAX_AUTO_REPLY_TRIGGER_LEN = 200


@dataclass
class GuildResourceRefs:
    """Discord guild resources referenced by a validated module configuration."""

    channel_ids: list[int] = field(default_factory=list)
    role_ids: list[int] = field(default_factory=list)
    sticker_ids: list[int] = field(default_factory=list)
    emoji_values: list[str] = field(default_factory=list)


class BaseModuleConfig(BaseModel):
    """Base Pydantic schema for per-guild module configurations.

    Uses `extra="ignore"` so legacy DB JSON rows containing retired keys still load cleanly.
    """

    model_config = ConfigDict(extra="ignore")

    def referenced_resources(self) -> GuildResourceRefs:
        """Return all guild-scoped Discord resource IDs/values referenced by this config."""
        return GuildResourceRefs()


def _validate_triggers(items: list[str]) -> list[str]:
    cleaned: list[str] = []
    for item in items:
        stripped = item.strip()
        if not stripped:
            raise ValueError("觸發關鍵字不可為空白字串")
        if len(stripped) > MAX_AUTO_REPLY_TRIGGER_LEN:
            raise ValueError(f"單一觸發關鍵字不可超過 {MAX_AUTO_REPLY_TRIGGER_LEN} 字元")
        cleaned.append(stripped)
    return cleaned


def _parse_snowflake(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("Discord snowflake 不可為布林值")
    if isinstance(value, int):
        if value <= 0:
            raise ValueError("Discord snowflake 必須為正整數")
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped.isdigit():
            raise ValueError("Discord snowflake 必須為純數字字串")
        parsed = int(stripped)
        if parsed <= 0:
            raise ValueError("Discord snowflake 必須為正整數")
        return parsed
    raise ValueError("無效的 Discord snowflake 格式")


Snowflake = Annotated[
    int,
    BeforeValidator(_parse_snowflake),
    PlainSerializer(lambda v: str(v), return_type=str, when_used="json"),
]
OptionalSnowflake = Optional[Snowflake]


def _validate_yyyy_mm_dd(value: str) -> str:
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("日期格式必須為 YYYY-MM-DD") from exc
    return value


def _validate_hours(hours: list[int]) -> list[int]:
    deduped: list[int] = []
    for h in hours:
        if not isinstance(h, int) or isinstance(h, bool) or not (0 <= h <= 23):
            raise ValueError("小時數必須介於 0 到 23 之間")
        if h not in deduped:
            deduped.append(h)
    return sorted(deduped)


# ---------------------------------------------------------------------------
# Per-Module Config Schemas (22 Cogs)
# ---------------------------------------------------------------------------


class SayConfig(BaseModuleConfig):
    quick_messages: list[str] = Field(default_factory=list, max_length=50)

    @field_validator("quick_messages")
    @classmethod
    def _validate_quick_messages(cls, items: list[str]) -> list[str]:
        cleaned: list[str] = []
        for msg in items:
            s = msg.strip()
            if not s:
                continue
            if len(s) > 100:
                raise ValueError("預設訊息選項不可超過 100 字元")
            cleaned.append(s)
        return cleaned


class VoiceConfig(BaseModuleConfig):
    restrict_to_playground: bool = False
    allowed_channel_ids: list[Snowflake] = Field(default_factory=list)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=list(self.allowed_channel_ids))


class TraceLinkWarningConfig(BaseModuleConfig):
    warn_instagram: bool = True
    warn_facebook: bool = True
    fix_tweet_bot_id: OptionalSnowflake = 1164651057243238400
    ignored_channel_ids: list[Snowflake] = Field(default_factory=list)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=list(self.ignored_channel_ids))


class HealthConfig(BaseModuleConfig):
    channel_id: OptionalSnowflake = None
    endpoints: list[str] = Field(default_factory=list, max_length=MAX_HEALTH_ENDPOINTS)
    schedule_hours: list[int] = Field(default_factory=lambda: [0, 8, 16])

    @field_validator("endpoints")
    @classmethod
    def _validate_endpoints(cls, items: list[str], info: ValidationInfo) -> list[str]:
        if len(items) > MAX_HEALTH_ENDPOINTS:
            raise ValueError(f"健康檢查端點上限為 {MAX_HEALTH_ENDPOINTS} 個")
        skip_dns = bool((info.context or {}).get("skip_dns", False))
        return [validate_public_http_url(url, resolve_dns=not skip_dns) for url in items]

    @field_validator("schedule_hours")
    @classmethod
    def _validate_schedule_hours(cls, hours: list[int]) -> list[int]:
        return _validate_hours(hours)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=[self.channel_id] if self.channel_id is not None else [])


class CountdownItem(BaseModel):
    channel_id: Snowflake
    target_date: str
    template: str = Field(min_length=1, max_length=100)

    @field_validator("target_date")
    @classmethod
    def _validate_date(cls, value: str) -> str:
        return _validate_yyyy_mm_dd(value)


class RoutineManageConfig(BaseModuleConfig):
    countdowns: list[CountdownItem] = Field(default_factory=list, max_length=20)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=[item.channel_id for item in self.countdowns])


class CustomRoutineItem(BaseModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    channel_id: Snowflake
    hours: list[int] = Field(default_factory=lambda: [0])
    message: str = Field(min_length=1, max_length=1900)
    target_date: Optional[str] = None
    event_days: int = Field(default=0, ge=0, le=7)
    mention_user_ids: list[Snowflake] = Field(default_factory=list)
    kind: Literal["daily", "countdown", "anniversary", "one_time"] = "daily"

    @field_validator("hours")
    @classmethod
    def _validate_routine_hours(cls, hours: list[int]) -> list[int]:
        validated = _validate_hours(hours)
        if not validated:
            raise ValueError("至少需要設定一個執行小時")
        return validated

    @field_validator("target_date")
    @classmethod
    def _validate_target_date(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        return _validate_yyyy_mm_dd(value)

    @model_validator(mode="after")
    def _validate_kind_target_date(self) -> "CustomRoutineItem":
        if self.kind != "daily" and not self.target_date:
            raise ValueError("非每日排程（倒數、紀念日或單次提醒）必須指定目標日期")
        return self


class RoutineMessageConfig(BaseModuleConfig):
    greeting_enabled: bool = False
    greeting_channel_id: OptionalSnowflake = None
    greeting_hour: int = Field(default=9, ge=0, le=23)
    custom_routines: list[CustomRoutineItem] = Field(default_factory=list, max_length=50)

    def referenced_resources(self) -> GuildResourceRefs:
        channel_ids = [self.greeting_channel_id] if self.greeting_channel_id is not None else []
        channel_ids.extend(item.channel_id for item in self.custom_routines)
        return GuildResourceRefs(channel_ids=channel_ids)


class FunPunishConfig(BaseModuleConfig):
    rate_limit_count: int = Field(default=3, ge=1, le=100)
    rate_limit_window_sec: int = Field(default=60, ge=5, le=86400)


class GachaConfig(BaseModuleConfig):
    restrict_to_playground: bool = False
    allowed_channel_ids: list[Snowflake] = Field(default_factory=list)
    emoji_n: str = Field(default="🟦", min_length=1, max_length=100)
    emoji_r: str = Field(default="🟨", min_length=1, max_length=100)
    emoji_sr: str = Field(default="🟪", min_length=1, max_length=100)
    normal_rates: list[int] = Field(default_factory=lambda: [785, 185, 30])
    fes_rates: list[int] = Field(default_factory=lambda: [755, 185, 60])

    @field_validator("normal_rates", "fes_rates")
    @classmethod
    def _validate_rates(cls, rates: list[int]) -> list[int]:
        if len(rates) != 3:
            raise ValueError("機率陣列必須剛好包含 3 個數值 [N, R, SR]")
        if any(r < 0 for r in rates) or sum(rates) <= 0:
            raise ValueError("機率數值不可為負且總和必須大於 0")
        return rates

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(
            channel_ids=list(self.allowed_channel_ids),
            emoji_values=[self.emoji_n, self.emoji_r, self.emoji_sr],
        )


class LottoConfig(BaseModuleConfig):
    admin_only_manage: bool = False
    rate_limit_sec: int = Field(default=5, ge=1, le=3600)


OmikujiResultType = Literal["Daikichi", "Chukichi", "Shokichi", "Kichi", "Suekichi", "Kyo", "Daikyo"]


class OmikujiSpecialEvent(BaseModel):
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    message: str = Field(min_length=1, max_length=1900)
    pic_filename: Optional[str] = None
    forced_result: Optional[OmikujiResultType] = None
    user_ids: list[Snowflake] = Field(default_factory=list)

    @field_validator("pic_filename")
    @classmethod
    def _validate_pic_filename(cls, value: Optional[str]) -> Optional[str]:
        if value is None or value == "":
            return None
        validate_static_basename(value, OMIKUJI_STATIC_DIR)
        return value

    @field_validator("forced_result", mode="before")
    @classmethod
    def _normalize_forced_result(cls, value: Any) -> Any:
        if value == "":
            return None
        return value


class OmikujiConfig(BaseModuleConfig):
    restrict_to_playground: bool = False
    allowed_channel_ids: list[Snowflake] = Field(default_factory=list)
    daily_reset_channel_id: OptionalSnowflake = None
    daikyo_commend_enabled: bool = True
    special_events: list[OmikujiSpecialEvent] = Field(default_factory=list, max_length=100)

    @model_validator(mode="before")
    @classmethod
    def _merge_legacy_exam_days(cls, data: Any) -> Any:
        """Convert legacy exam_days [[month, day], ...] into special_events with forced_result='Daikichi'."""
        if not isinstance(data, dict):
            return data
        legacy_exam_days = data.get("exam_days")
        if not isinstance(legacy_exam_days, list) or not legacy_exam_days:
            return data
        merged = dict(data)
        merged.pop("exam_days", None)
        events = list(merged.get("special_events") or [])
        for pair in legacy_exam_days:
            if isinstance(pair, (list, tuple)) and len(pair) == 2:
                month, day = pair
                events.append(
                    {
                        "month": month,
                        "day": day,
                        "message": "抽到的籤是：Daikichi，祝各位考生考試順利！",
                        "pic_filename": "Daikichi.jpg",
                        "forced_result": "Daikichi",
                        "user_ids": [],
                    }
                )
        merged["special_events"] = events
        return merged

    def referenced_resources(self) -> GuildResourceRefs:
        channel_ids = list(self.allowed_channel_ids)
        if self.daily_reset_channel_id is not None:
            channel_ids.append(self.daily_reset_channel_id)
        return GuildResourceRefs(channel_ids=channel_ids)


class CommendConfig(BaseModuleConfig):
    timeout_threshold: int = Field(default=3, ge=1, le=100)
    timeout_seconds: int = Field(default=60, ge=5, le=2419200)
    enable_auto_timeout: bool = True


class AdminRemindConfig(BaseModuleConfig):
    channel_id: OptionalSnowflake = None
    cooldown_minutes: int = Field(default=5, ge=1, le=1440)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=[self.channel_id] if self.channel_id is not None else [])


class ManageConfig(BaseModuleConfig):
    log_channel_id: OptionalSnowflake = None

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=[self.log_channel_id] if self.log_channel_id is not None else [])


class LogConfig(BaseModuleConfig):
    record_command_logs: bool = True
    channel_log_channel_id: OptionalSnowflake = None
    allowed_role_ids: list[Snowflake] = Field(default_factory=list)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(
            channel_ids=[self.channel_log_channel_id] if self.channel_log_channel_id is not None else [],
            role_ids=list(self.allowed_role_ids),
        )


class MemberConfig(BaseModuleConfig):
    auto_detect: bool = False
    required_role_id: OptionalSnowflake = None
    missing_role_id: OptionalSnowflake = None
    notify_role_id: OptionalSnowflake = None
    bot_role_id: OptionalSnowflake = None

    def referenced_resources(self) -> GuildResourceRefs:
        role_ids = [rid for rid in (self.required_role_id, self.missing_role_id, self.notify_role_id, self.bot_role_id) if rid is not None]
        return GuildResourceRefs(role_ids=role_ids)


class AutoReplyRule(BaseModel):
    reply: str = Field(min_length=1, max_length=1900)
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    triggers: list[str] = Field(min_length=1, max_length=50)

    @field_validator("triggers")
    @classmethod
    def _validate_rule_triggers(cls, items: list[str]) -> list[str]:
        return _validate_triggers(items)


class AutoReplyStickerRule(BaseModel):
    sticker_id: Snowflake
    probability: float = Field(default=1.0, ge=0.0, le=1.0)
    triggers: list[str] = Field(min_length=1, max_length=50)

    @field_validator("triggers")
    @classmethod
    def _validate_sticker_triggers(cls, items: list[str]) -> list[str]:
        return _validate_triggers(items)


class AutoReplySpecialCareRule(BaseModel):
    user_id: Snowflake
    reply: str = Field(min_length=1, max_length=1900)
    is_media: bool = False
    probability: float = Field(default=0.003, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_media_basename(self) -> "AutoReplySpecialCareRule":
        if self.is_media:
            validate_static_basename(self.reply, STATIC_DIR)
        return self


class AutoReplyWebhookRule(BaseModel):
    webhook_user_id: Snowflake
    channel_id: Snowflake
    reply: str = Field(min_length=1, max_length=1900)
    probability: float = Field(default=0.002, ge=0.0, le=1.0)
    ignore_user_ids: list[Snowflake] = Field(default_factory=list)


class AutoReplyConfig(BaseModuleConfig):
    ignored_channel_ids: list[Snowflake] = Field(default_factory=list)
    replies: list[AutoReplyRule] = Field(default_factory=list, max_length=100)
    tagged_replies: list[AutoReplyRule] = Field(default_factory=list, max_length=100)
    sticker_replies: list[AutoReplyStickerRule] = Field(default_factory=list, max_length=50)
    special_care: list[AutoReplySpecialCareRule] = Field(default_factory=list, max_length=50)
    webhook_replies: list[AutoReplyWebhookRule] = Field(default_factory=list, max_length=50)

    def referenced_resources(self) -> GuildResourceRefs:
        channel_ids = list(self.ignored_channel_ids)
        channel_ids.extend(item.channel_id for item in self.webhook_replies)
        return GuildResourceRefs(
            channel_ids=channel_ids,
            sticker_ids=[item.sticker_id for item in self.sticker_replies],
        )


class EnrichConfig(BaseModuleConfig):
    allowed_channel_ids: list[Snowflake] = Field(default_factory=list)
    online_remind_channel_id: OptionalSnowflake = None
    trigger_probability: float = Field(default=0.25, ge=0.0, le=1.0)
    online_remind_probability: float = Field(default=0.25, ge=0.0, le=1.0)

    def referenced_resources(self) -> GuildResourceRefs:
        channel_ids = list(self.allowed_channel_ids)
        if self.online_remind_channel_id is not None:
            channel_ids.append(self.online_remind_channel_id)
        return GuildResourceRefs(channel_ids=channel_ids)


class RecordConfig(BaseModuleConfig):
    output_channel_id: OptionalSnowflake = None
    drive_upload_enabled: bool = False
    google_drive_folder_id: Optional[str] = Field(default=None, max_length=256)
    auto_restart_minutes: int = Field(default=60, ge=5, le=360)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(channel_ids=[self.output_channel_id] if self.output_channel_id is not None else [])


class CustomConfig(BaseModuleConfig):
    pass


class HaltConfig(BaseModuleConfig):
    allowed_role_ids: list[Snowflake] = Field(default_factory=list)

    def referenced_resources(self) -> GuildResourceRefs:
        return GuildResourceRefs(role_ids=list(self.allowed_role_ids))


class CogUpdateConfig(BaseModuleConfig):
    pass


class EnvironmentConfig(BaseModuleConfig):
    pass
