import asyncio
import json
import logging
import threading
import time
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from internal import db
from internal.module_schemas import (
    ALLOWED_STATIC_IMAGE_EXTENSIONS,
    AdminRemindConfig,
    AutoReplyConfig,
    BaseModuleConfig,
    CogUpdateConfig,
    CommendConfig,
    EnrichConfig,
    EnvironmentConfig,
    FunPunishConfig,
    GachaConfig,
    HaltConfig,
    HealthConfig,
    LogConfig,
    LottoConfig,
    ManageConfig,
    MemberConfig,
    OmikujiConfig,
    RecordConfig,
    RoutineManageConfig,
    RoutineMessageConfig,
    SayConfig,
    TraceLinkWarningConfig,
    VoiceConfig,
    validate_public_http_url,
    validate_static_basename,
)
from model import guild as guild_model

if TYPE_CHECKING:
    from internal.discord_guards import (
        is_developer,
        is_guild_admin,
        is_in_bot_playground,
        is_in_bot_playground_async,
        is_operator,
        is_operator_async,
        is_unlimited,
        is_unlimited_async,
        is_worker,
        is_worker_async,
        require_module,
    )

logger = logging.getLogger(__name__)

# Re-export canonical UTC-naive helper and security validators
utc_now_naive = db.utc_now_naive

_DISCORD_GUARD_EXPORTS = frozenset(
    {
        "require_module",
        "is_developer",
        "is_guild_admin",
        "is_operator",
        "is_operator_async",
        "is_worker",
        "is_worker_async",
        "is_in_bot_playground",
        "is_in_bot_playground_async",
        "is_unlimited",
        "is_unlimited_async",
    }
)

__all__ = [
    "MODULE_REGISTRY",
    "ModuleDefinition",
    "GuildCoreConfigData",
    "ModuleState",
    "GuildConfigStore",
    "config_store",
    "require_module",
    "is_developer",
    "is_guild_admin",
    "is_operator",
    "is_operator_async",
    "is_worker",
    "is_worker_async",
    "is_in_bot_playground",
    "is_in_bot_playground_async",
    "is_unlimited",
    "is_unlimited_async",
    "ALLOWED_STATIC_IMAGE_EXTENSIONS",
    "validate_public_http_url",
    "validate_static_basename",
    "utc_now_naive",
    "to_guild_local",
    "from_guild_local",
]


@dataclass(frozen=True)
class ModuleDefinition:
    key: str
    display_name: str
    description: str
    category: str
    schema: type[BaseModuleConfig]
    default_enabled: bool = False
    is_global_dev_only: bool = False


MODULE_REGISTRY: dict[str, ModuleDefinition] = {
    # Group 1: 核心工具 (core)
    "say": ModuleDefinition(
        key="say",
        display_name="代發與排程訊息",
        description="讓全域開發者以機器人身分傳送訊息、回覆訊息或排程發送。",
        category="core",
        schema=SayConfig,
    ),
    "voice": ModuleDefinition(
        key="voice",
        display_name="語音預約踢出",
        description="預約於指定時間將使用者移出語音頻道。",
        category="core",
        schema=VoiceConfig,
    ),
    "trace_link_warning": ModuleDefinition(
        key="trace_link_warning",
        display_name="追蹤連結警告",
        description="偵測含有個人追蹤參數的 Instagram / Facebook 連結並提供一鍵刪除。",
        category="core",
        schema=TraceLinkWarningConfig,
    ),
    # Group 2: 排程任務 (scheduled)
    "health": ModuleDefinition(
        key="health",
        display_name="服務健康檢查",
        description="定時或手動檢查指定公開網站端點的 HTTP 運作狀態。",
        category="scheduled",
        schema=HealthConfig,
    ),
    "routine_manage": ModuleDefinition(
        key="routine_manage",
        display_name="倒數頻道更名",
        description="每日午夜自動更新指定頻道名稱以顯示目標日期倒數天數。",
        category="scheduled",
        schema=RoutineManageConfig,
    ),
    "routine_message": ModuleDefinition(
        key="routine_message",
        display_name="定時問候與提醒",
        description="定時發送每日早安問候與自訂週期性／倒數／紀念日訊息。",
        category="scheduled",
        schema=RoutineMessageConfig,
    ),
    # Group 3: 互動娛樂 (interactive)
    "fun_punish": ModuleDefinition(
        key="fun_punish",
        display_name="趣味禁言投票",
        description="發起趣味禁言或自我禁言投票請求。",
        category="interactive",
        schema=FunPunishConfig,
    ),
    "gacha": ModuleDefinition(
        key="gacha",
        display_name="抽卡模擬器",
        description="提供普通池與 FES 池的單抽、十連抽卡模擬指令。",
        category="interactive",
        schema=GachaConfig,
    ),
    "lotto": ModuleDefinition(
        key="lotto",
        display_name="隨機抽籤池",
        description="維護伺服器專屬名單並隨機抽取幸運成員。",
        category="interactive",
        schema=LottoConfig,
    ),
    "omikuji": ModuleDefinition(
        key="omikuji",
        display_name="每日運勢抽籤",
        description="每日運勢抽籤、歷史紀錄查詢、考季大吉與特殊節日事件。",
        category="interactive",
        schema=OmikujiConfig,
    ),
    "commend": ModuleDefinition(
        key="commend",
        display_name="成員表揚紀錄",
        description="記錄成員表揚次數，達到門檻時可選擇自動觸發趣味禁言。",
        category="interactive",
        schema=CommendConfig,
    ),
    # Group 4: 管理紀錄 (admin)
    "admin_remind": ModuleDefinition(
        key="admin_remind",
        display_name="管理頻道 Webhook 提醒",
        description="管理頻道有新訊息時以 Webhook 附帶 @mention 轉發提醒已訂閱的全域開發者（含冷卻時間，並刪除原訊息；訂閱切換指令僅限全域開發者使用）。",
        category="admin",
        schema=AdminRemindConfig,
    ),
    "manage": ModuleDefinition(
        key="manage",
        display_name="頻道管理與備份刪除",
        description="刪除頻道前自動匯出聊天紀錄並備份至指定紀錄頻道。",
        category="admin",
        schema=ManageConfig,
    ),
    "log": ModuleDefinition(
        key="log",
        display_name="指令與頻道紀錄",
        description="記錄斜線指令使用歷史與手動備份頻道對話。",
        category="admin",
        schema=LogConfig,
    ),
    "member": ModuleDefinition(
        key="member",
        display_name="成員身分組檢查",
        description="自動偵測缺少指定身分組的成員並提供批次管理指令。",
        category="admin",
        schema=MemberConfig,
    ),
    # Group 5: 進階選用 (optional)
    "auto_reply": ModuleDefinition(
        key="auto_reply",
        display_name="關鍵字自動回覆",
        description="依據關鍵字、拼音、貼圖、特定成員或 Webhook 規則自動回覆。",
        category="optional",
        schema=AutoReplyConfig,
    ),
    "enrich": ModuleDefinition(
        key="enrich",
        display_name="分身語錄與上線提醒",
        description="透過 Webhook 以自訂分身發送語錄，並於成員上線時發送提醒。",
        category="optional",
        schema=EnrichConfig,
    ),
    "record": ModuleDefinition(
        key="record",
        display_name="語音頻道錄音",
        description="錄製語音頻道音檔並打包輸出至文字頻道或 Google 雲端硬碟。",
        category="optional",
        schema=RecordConfig,
    ),
    # Group 6: 開發者系統 (system — global developer_ids only)
    "halt": ModuleDefinition(
        key="halt",
        display_name="緊急停機指令",
        description="僅限全域開發者使用的機器人安全停機指令。",
        category="system",
        schema=HaltConfig,
        is_global_dev_only=True,
    ),
    "cogupdate": ModuleDefinition(
        key="cogupdate",
        display_name="開發者 Cog 熱更新",
        description="僅限全域開發者使用的 Cog 檔案更新工具（預設停用）。",
        category="system",
        schema=CogUpdateConfig,
        is_global_dev_only=True,
    ),
    "environment": ModuleDefinition(
        key="environment",
        display_name="開發者環境維護",
        description="僅限全域開發者使用的環境維護工具（預設停用）。",
        category="system",
        schema=EnvironmentConfig,
        is_global_dev_only=True,
    ),
}


@dataclass
class GuildCoreConfigData:
    guild_id: int
    timezone: str = "Asia/Taipei"
    bot_playground_channel_id: Optional[int] = None
    admin_channel_id: Optional[int] = None
    channel_log_channel_id: Optional[int] = None
    worker_channel_id: Optional[int] = None
    offtopic_channel_id: Optional[int] = None
    test_channel_id: Optional[int] = None
    tts_channel_id: Optional[int] = None
    operator_role_ids: list[int] = field(default_factory=list)
    worker_role_ids: list[int] = field(default_factory=list)
    updated_at: Optional[datetime] = None
    updated_by: Optional[int] = None


@dataclass
class ModuleState:
    enabled: bool
    config: BaseModuleConfig
    updated_at: Optional[datetime] = None
    updated_by: Optional[int] = None


@dataclass
class _GuildCacheEntry:
    core: GuildCoreConfigData
    modules: dict[str, ModuleState]
    loaded_at: float


def _parse_int_list(raw_json: Optional[str]) -> list[int]:
    if not raw_json:
        return []
    try:
        parsed = json.loads(raw_json)
        if isinstance(parsed, list):
            return [int(x) for x in parsed if isinstance(x, (int, str)) and str(x).isdigit()]
    except Exception:
        pass
    return []


def _get_zoneinfo(tz_name: str) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return ZoneInfo("Asia/Taipei")


def to_guild_local(dt: datetime, tz_name: str = "Asia/Taipei") -> datetime:
    """Convert a UTC-naive (or aware) datetime to a timezone-aware guild-local datetime."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_get_zoneinfo(tz_name))


def from_guild_local(dt: datetime, tz_name: str = "Asia/Taipei") -> datetime:
    """Convert a guild-local (naive or aware) datetime to a UTC-naive datetime for DB storage."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_get_zoneinfo(tz_name))
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


class GuildConfigStore:
    """Thread-safe in-memory TTL cache backed by SQLite GuildCoreConfig & GuildModuleConfig."""

    def __init__(self, ttl_seconds: float = 300.0) -> None:
        self._ttl = ttl_seconds
        self._lock = threading.RLock()
        self._cache: dict[int, _GuildCacheEntry] = {}
        self._guild_gens: dict[int, int] = {}
        self._global_gen: int = 0
        self._guild_load_locks: dict[int, threading.Lock] = {}

    def _validate_module_key(self, module_key: str) -> ModuleDefinition:
        defn = MODULE_REGISTRY.get(module_key)
        if defn is None:
            raise KeyError(f"Unknown module_key: {module_key}")
        return defn

    def _parse_module_config(self, defn: ModuleDefinition, raw_json: str) -> BaseModuleConfig:
        try:
            data = json.loads(raw_json) if raw_json else {}
            if not isinstance(data, dict):
                data = {}
            return defn.schema.model_validate(data, context={"skip_dns": True})
        except Exception as exc:
            logger.warning("Failed to parse config_json for module %s, falling back to defaults: %s", defn.key, exc)
            return defn.schema()

    def _load_guild_entry(self, guild_id: int) -> _GuildCacheEntry:
        core_row = guild_model.get_core_config(guild_id)
        if core_row is None:
            core = GuildCoreConfigData(guild_id=guild_id)
        else:
            core = GuildCoreConfigData(
                guild_id=guild_id,
                timezone=core_row.timezone or "Asia/Taipei",
                bot_playground_channel_id=core_row.bot_playground_channel_id,
                admin_channel_id=core_row.admin_channel_id,
                channel_log_channel_id=core_row.channel_log_channel_id,
                worker_channel_id=core_row.worker_channel_id,
                offtopic_channel_id=core_row.offtopic_channel_id,
                test_channel_id=core_row.test_channel_id,
                tts_channel_id=core_row.tts_channel_id,
                operator_role_ids=_parse_int_list(core_row.operator_role_ids_json),
                worker_role_ids=_parse_int_list(core_row.worker_role_ids_json),
                updated_at=core_row.updated_at,
                updated_by=core_row.updated_by,
            )

        rows_by_key = {row.module_key: row for row in guild_model.list_module_configs(guild_id)}
        modules: dict[str, ModuleState] = {}
        for key, defn in MODULE_REGISTRY.items():
            row = rows_by_key.get(key)
            if row is None:
                modules[key] = ModuleState(enabled=defn.default_enabled, config=defn.schema())
            else:
                modules[key] = ModuleState(
                    enabled=bool(row.enabled),
                    config=self._parse_module_config(defn, row.config_json),
                    updated_at=row.updated_at,
                    updated_by=row.updated_by,
                )

        return _GuildCacheEntry(core=core, modules=modules, loaded_at=time.monotonic())

    def _get_warm_entry(self, guild_id: int) -> Optional[_GuildCacheEntry]:
        now = time.monotonic()
        with self._lock:
            entry = self._cache.get(guild_id)
            if entry is not None and (now - entry.loaded_at) < self._ttl:
                return entry
        return None

    def _get_entry(self, guild_id: int) -> _GuildCacheEntry:
        warm = self._get_warm_entry(guild_id)
        if warm is not None:
            return warm

        with self._lock:
            load_lock = self._guild_load_locks.setdefault(guild_id, threading.Lock())

        with load_lock:
            now = time.monotonic()
            with self._lock:
                entry = self._cache.get(guild_id)
                if entry is not None and (now - entry.loaded_at) < self._ttl:
                    return entry
                global_gen = self._global_gen
                guild_gen = self._guild_gens.get(guild_id, 0)
            loaded = self._load_guild_entry(guild_id)
            with self._lock:
                if self._global_gen == global_gen and self._guild_gens.get(guild_id, 0) == guild_gen:
                    self._cache[guild_id] = loaded
                return loaded

    async def _get_entry_async(self, guild_id: int) -> _GuildCacheEntry:
        warm = self._get_warm_entry(guild_id)
        if warm is not None:
            return warm
        return await asyncio.to_thread(self._get_entry, guild_id)

    def get_core_config(self, guild_id: int) -> GuildCoreConfigData:
        return self._get_entry(guild_id).core

    async def get_core_config_async(self, guild_id: int) -> GuildCoreConfigData:
        return (await self._get_entry_async(guild_id)).core

    def is_module_enabled(self, guild_id: int, module_key: str) -> bool:
        self._validate_module_key(module_key)
        return self._get_entry(guild_id).modules[module_key].enabled

    async def is_module_enabled_async(self, guild_id: int, module_key: str) -> bool:
        self._validate_module_key(module_key)
        return (await self._get_entry_async(guild_id)).modules[module_key].enabled

    def get_module_config(self, guild_id: int, module_key: str) -> BaseModuleConfig:
        self._validate_module_key(module_key)
        return self._get_entry(guild_id).modules[module_key].config

    async def get_module_config_async(self, guild_id: int, module_key: str) -> BaseModuleConfig:
        self._validate_module_key(module_key)
        return (await self._get_entry_async(guild_id)).modules[module_key].config

    def get_module_state(self, guild_id: int, module_key: str) -> ModuleState:
        self._validate_module_key(module_key)
        return self._get_entry(guild_id).modules[module_key]

    def get_all_module_states(self, guild_id: int) -> dict[str, ModuleState]:
        return dict(self._get_entry(guild_id).modules)

    def list_enabled_guilds(self, module_key: str) -> list[int]:
        self._validate_module_key(module_key)
        return guild_model.list_enabled_guild_ids(module_key)

    def count_enabled_modules_by_guild(
        self,
        guild_ids: Sequence[int],
        *,
        include_dev_only: bool = False,
    ) -> dict[int, int]:
        """Count enabled modules per guild in one GROUP BY query (excludes dev-only modules by default)."""
        allowed_keys = [key for key, defn in MODULE_REGISTRY.items() if include_dev_only or not defn.is_global_dev_only]
        return guild_model.count_enabled_modules_by_guild(guild_ids, allowed_keys=allowed_keys)

    def update_core_config(
        self,
        guild_id: int,
        data: dict[str, Any],
        updated_by: Optional[int] = None,
    ) -> GuildCoreConfigData:
        values: dict[str, Any] = {}
        scalar_keys = (
            "timezone",
            "bot_playground_channel_id",
            "admin_channel_id",
            "channel_log_channel_id",
            "worker_channel_id",
            "offtopic_channel_id",
            "test_channel_id",
            "tts_channel_id",
        )
        for key in scalar_keys:
            if key in data:
                values[key] = data[key]
        if "operator_role_ids" in data:
            values["operator_role_ids_json"] = json.dumps([int(x) for x in (data["operator_role_ids"] or [])])
        if "worker_role_ids" in data:
            values["worker_role_ids_json"] = json.dumps([int(x) for x in (data["worker_role_ids"] or [])])

        guild_model.upsert_core_config(guild_id, values, updated_by=updated_by)
        self.invalidate(guild_id)
        return self.get_core_config(guild_id)

    def update_module_config(
        self,
        guild_id: int,
        module_key: str,
        enabled: bool,
        config: dict[str, Any],
        updated_by: Optional[int] = None,
        *,
        skip_dns: bool = False,
    ) -> ModuleState:
        defn = self._validate_module_key(module_key)
        validated = defn.schema.model_validate(config or {}, context={"skip_dns": skip_dns})
        config_json = json.dumps(validated.model_dump(mode="python"), ensure_ascii=False)
        guild_model.upsert_module_config(
            guild_id=guild_id,
            module_key=module_key,
            enabled=bool(enabled),
            config_json=config_json,
            updated_by=updated_by,
        )
        self.invalidate(guild_id)
        return self.get_module_state(guild_id, module_key)

    def bulk_update_module_enabled(
        self,
        guild_id: int,
        module_keys: Sequence[str],
        enabled: bool,
        updated_by: Optional[int] = None,
    ) -> dict[str, ModuleState]:
        """Toggle `enabled` for multiple modules in one atomic transaction without overwriting `config_json`."""
        validated_keys: list[str] = []
        seen: set[str] = set()
        for key in module_keys:
            self._validate_module_key(key)
            if key not in seen:
                seen.add(key)
                validated_keys.append(key)

        if validated_keys:
            guild_model.bulk_set_modules_enabled(
                guild_id=guild_id,
                module_keys=validated_keys,
                enabled=bool(enabled),
                updated_by=updated_by,
            )
            self.invalidate(guild_id)
        return self.get_all_module_states(guild_id)

    def invalidate(self, guild_id: Optional[int] = None) -> None:
        with self._lock:
            if guild_id is None:
                self._global_gen += 1
                self._guild_gens.clear()
                self._cache.clear()
            else:
                self._guild_gens[guild_id] = self._guild_gens.get(guild_id, 0) + 1
                self._cache.pop(guild_id, None)

    def invalidate_all(self) -> None:
        self.invalidate(None)

    def ensure_guild_record(
        self,
        guild_id: int,
        name: str,
        icon_hash: Optional[str] = None,
    ) -> None:
        guild_model.upsert_guild(guild_id=guild_id, name=name, icon_hash=icon_hash, is_active=True)

    def mark_guild_inactive(self, guild_id: int) -> None:
        guild_model.mark_guild_inactive(guild_id)
        self.invalidate(guild_id)


config_store = GuildConfigStore()

# Ref-counted per-guild asyncio locks serializing core/module config mutations
# across Web API routes and Discord slash commands.
_guild_config_locks: dict[int, tuple[asyncio.Lock, int]] = {}


@asynccontextmanager
async def guild_config_mutation_lock(guild_id: int) -> AsyncIterator[None]:
    """Serialize read-validate-write config mutations for a single guild."""
    entry = _guild_config_locks.get(guild_id)
    if entry is None:
        lock, waiters = asyncio.Lock(), 0
    else:
        lock, waiters = entry
    _guild_config_locks[guild_id] = (lock, waiters + 1)
    try:
        async with lock:
            yield
    finally:
        cur_lock, cur_waiters = _guild_config_locks[guild_id]
        if cur_waiters <= 1:
            _guild_config_locks.pop(guild_id, None)
        else:
            _guild_config_locks[guild_id] = (cur_lock, cur_waiters - 1)


def __getattr__(name: str) -> Any:
    """Lazily re-export py-cord guard helpers so non-Discord callers (e.g. FastAPI) do not import discord."""
    if name in _DISCORD_GUARD_EXPORTS:
        from internal import discord_guards

        return getattr(discord_guards, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_DISCORD_GUARD_EXPORTS))
