"""feat(db): multi-guild schema, config tables, and legacy backfill

Revision ID: 500d764b793f
Revises: e9e262a32c9a
Create Date: 2026-12-25 19:43:23.501107

"""

import json
import logging
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional, Sequence, Union

import sqlalchemy as sa
import sqlmodel
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "500d764b793f"
down_revision: Union[str, Sequence[str], None] = "e9e262a32c9a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

logger = logging.getLogger("alembic.runtime.migration")

_EXISTING_TABLES = (
    "commendation",
    "commandlog",
    "lotto",
    "omikujidraw",
    "scheduledmessage",
    "userwebhookdata",
    "kickreservation",
)

# Migration-only snapshot of legacy AnonTaiwan IDs (removed from internal/utils.py)
_LEGACY_ADMIN_CHANNEL_ID = 1357392625992466653
_LEGACY_OFFTOPIC_CHANNEL_ID = 1354880766126985358
_LEGACY_BOT_PLAYGROUND_CHANNEL_ID = 1407248459949543455
_LEGACY_COSPLAY_CHANNEL_ID = 1393601688157421792
_LEGACY_TEST_CHANNEL_ID = 1405253533540024340
_LEGACY_TTS_CHANNEL_ID = 1365650391496134656
_LEGACY_CHANNEL_LOG_CHANNEL_ID = 1452275801230671935
_LEGACY_WORKER_CHANNEL_ID = 1447639940681830451

_LEGACY_MYGO_ROLE_ID = 1357307636382699631
_LEGACY_NOTIFY_ROLE_ID = 1359436045837406329
_LEGACY_NO_MYGO_ROLE_ID = 1411978158240174160
_LEGACY_SOCIAL_MEDIA_MANAGER_ROLE_ID = 1359938675768557719
_LEGACY_BOT_ROLE_ID = 1354877034991456480
_LEGACY_DEVELOPER_ROLE_ID = 1361994254536409088
_LEGACY_WORKER_ROLE_ID = 1447639989126037534
_LEGACY_CONFERENCE_FOLDER_ID = "11IjCJgEVHM7Uimzr8QrswknHbb1vBkzo"


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _resolve_json_dir() -> Path:
    override = os.environ.get("LEGACY_JSON_DIR")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[2] / "JSON"


def _resolve_legacy_guild_id() -> int:
    env_val = os.environ.get("LEGACY_GUILD_ID", "").strip()
    if not env_val:
        return 0
    try:
        return int(env_val)
    except ValueError as exc:
        raise RuntimeError(f"Invalid LEGACY_GUILD_ID environment variable: {env_val!r}") from exc


def _has_existing_db_rows(conn: sa.Connection) -> bool:
    inspector = sa.inspect(conn)
    existing_table_names = set(inspector.get_table_names())
    for tbl in _EXISTING_TABLES:
        if tbl in existing_table_names:
            count = conn.execute(sa.text(f"SELECT COUNT(*) FROM {tbl}")).scalar() or 0
            if int(count) > 0:
                return True
    return False


def _has_legacy_json_files(json_dir: Path) -> bool:
    return any((json_dir / fname).is_file() for fname in ("enrich.json", "member.json", "admin_remind.json"))


def _read_json_file(path: Path) -> Optional[Any]:
    if not path.is_file():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.warning("Failed to read legacy JSON file %s: %s", path, exc)
        return None


def _build_legacy_module_configs(json_dir: Path) -> list[tuple[str, bool, dict[str, Any]]]:
    member_json = _read_json_file(json_dir / "member.json")
    member_auto_detect = bool(member_json.get("auto_detect", False)) if isinstance(member_json, dict) else False

    return [
        (
            "say",
            True,
            {
                "quick_messages": [
                    "屌你老母",
                    "# 羊 駝 病 毒",
                    "對了！說到機...",
                    "咪咪洛德 幹他",
                    "掐囉～(∠·ω< )⌒★",
                    "要支持阿農台灣一輩子喔 👊",
                ],
                "allow_guild_admins": True,
            },
        ),
        (
            "voice",
            True,
            {
                "restrict_to_playground": True,
                "allowed_channel_ids": [],
            },
        ),
        (
            "trace_link_warning",
            True,
            {
                "warn_instagram": True,
                "warn_facebook": True,
                "fix_tweet_bot_id": 1164651057243238400,
                "ignored_channel_ids": [],
            },
        ),
        (
            "health",
            True,
            {
                "channel_id": _LEGACY_TEST_CHANNEL_ID,
                "endpoints": ["https://anontaiwan.meme"],
                "schedule_hours": [0, 8, 16],
            },
        ),
        (
            "routine_manage",
            True,
            {
                "countdowns": [
                    {
                        "channel_id": 1449977990778720286,
                        "target_date": "2027-02-28",
                        "template": "距離{year_prefix} 2 月 28 日還有 {days} 天",
                    },
                    {
                        "channel_id": 1487506150831427604,
                        "target_date": "2027-07-13",
                        "template": "距離{year_prefix} 7 月 13 日還有 {days} 天",
                    },
                ],
            },
        ),
        (
            "routine_message",
            True,
            {
                "greeting_enabled": True,
                "greeting_channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                "greeting_hour": 9,
                "custom_routines": [
                    {
                        "id": "fall_remind_13",
                        "name": "每日女裝提醒 (1/2)",
                        "channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                        "hours": [13],
                        "message": "每日提醒琪涵雅女裝 (1/2)\n每日提醒優打女裝 (1/2)\n每日提醒高麗菜女裝 (1/2)",
                        "target_date": None,
                        "mention_user_ids": [],
                        "kind": "daily",
                    },
                    {
                        "id": "fall_remind_20",
                        "name": "每日女裝提醒 (2/2)",
                        "channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                        "hours": [20],
                        "message": "每日提醒琪涵雅女裝 (2/2)\n每日提醒優打女裝 (2/2)\n每日提醒高麗菜女裝 (2/2)",
                        "target_date": None,
                        "mention_user_ids": [],
                        "kind": "daily",
                    },
                    {
                        "id": "cap_remind",
                        "name": "國中教育會考倒數",
                        "channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                        "hours": [8],
                        "message": "距離 2026 國中教育會考還有 {days} 天，考生加油！",
                        "target_date": "2026-05-16",
                        "mention_user_ids": [854559172522409994],
                        "kind": "countdown",
                    },
                    {
                        "id": "anon_taiwan_anniversary",
                        "name": "阿農台灣成立週年紀念",
                        "channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                        "hours": [0],
                        "message": "今天是阿農台灣成立 {years} 週年紀念日！🎉🎉🎉\n大家要支持阿農台灣一輩子喔！👊",
                        "target_date": "2025-01-03",
                        "mention_user_ids": [],
                        "kind": "anniversary",
                    },
                ],
            },
        ),
        (
            "fun_punish",
            True,
            {
                "rate_limit_count": 3,
                "rate_limit_window_sec": 60,
            },
        ),
        (
            "gacha",
            True,
            {
                "restrict_to_playground": True,
                "allowed_channel_ids": [],
                "emoji_n": "<:BA_gacha_N:1407235400346505226>",
                "emoji_r": "<:BA_gacha_R:1407235415446126663>",
                "emoji_sr": "<:BA_gacha_SR:1407235426300858408>",
                "normal_rates": [785, 185, 30],
                "fes_rates": [755, 185, 60],
            },
        ),
        (
            "lotto",
            True,
            {
                "admin_only_manage": False,
                "rate_limit_sec": 5,
            },
        ),
        (
            "omikuji",
            True,
            {
                "restrict_to_playground": True,
                "allowed_channel_ids": [],
                "daily_reset_channel_id": _LEGACY_BOT_PLAYGROUND_CHANNEL_ID,
                "daikyo_commend_enabled": True,
                "exam_days": [[1, 17], [1, 18], [1, 19], [5, 16], [5, 17]],
                "special_events": [
                    {
                        "month": 1,
                        "day": 8,
                        "message": "抽到的籤是：大吉\n祝長期素食生日快樂",
                        "pic_filename": "female_suit.png",
                        "user_ids": [
                            838291392047743016,
                            1083753847220076574,
                            741308613993300058,
                            776808814455685120,
                            654273506921414656,
                        ],
                    },
                    {
                        "month": 10,
                        "day": 1,
                        "message": "抽到的籤是：大吉\n祝法堡店長生日快樂",
                        "pic_filename": "fabao.jpeg",
                        "user_ids": [],
                    },
                ],
            },
        ),
        (
            "commend",
            True,
            {
                "timeout_threshold": 3,
                "timeout_seconds": 60,
                "enable_auto_timeout": True,
            },
        ),
        (
            "admin_remind",
            True,
            {
                "channel_id": _LEGACY_ADMIN_CHANNEL_ID,
                "cooldown_minutes": 5,
            },
        ),
        (
            "manage",
            True,
            {
                "log_channel_id": _LEGACY_CHANNEL_LOG_CHANNEL_ID,
            },
        ),
        (
            "log",
            True,
            {
                "record_command_logs": True,
                "channel_log_channel_id": _LEGACY_CHANNEL_LOG_CHANNEL_ID,
            },
        ),
        (
            "member",
            True,
            {
                "auto_detect": member_auto_detect,
                "required_role_id": _LEGACY_MYGO_ROLE_ID,
                "missing_role_id": _LEGACY_NO_MYGO_ROLE_ID,
                "notify_role_id": _LEGACY_NOTIFY_ROLE_ID,
                "bot_role_id": _LEGACY_BOT_ROLE_ID,
            },
        ),
        (
            "auto_reply",
            True,
            {
                "ignored_channel_ids": [_LEGACY_TTS_CHANNEL_ID],
                "replies": [
                    {"reply": "咪咪洛德 幹他", "probability": 1.0, "triggers": ["mi1mi1luo4de2", "mi1mi1luo4de5"]},
                    {"reply": "掐囉～(∠·ω< )⌒★", "probability": 1.0, "triggers": ["掐"]},
                    {"reply": "# 羊 駝 病 毒", "probability": 0.25, "triggers": ["羊駝"]},
                    {"reply": "快用你那無敵的羊駝病毒想想辦法", "probability": 0.5, "triggers": ["羊駝病毒"]},
                    {"reply": "對了！說到機...", "probability": 1.0, "triggers": ["機吧"]},
                    {"reply": "不行", "probability": 1.0, "triggers": ["我可不可以吃東西"]},
                    {"reply": "你再問問看", "probability": 1.0, "triggers": ["你除了說不行，還會說什麼"]},
                    {"reply": "要支持阿農台灣一輩子喔 👊", "probability": 1.0, "triggers": ["一輩子"]},
                ],
                "tagged_replies": [
                    {"reply": "%s 被 琪涵雅的女裝 可愛死了", "probability": 1.0, "triggers": ["琪涵雅女裝"]},
                    {
                        "reply": "%s 被 優打的女裝 可愛死了",
                        "probability": 1.0,
                        "triggers": ["優打女裝", "yoda 女裝", "yoda女裝"],
                    },
                    {"reply": "%s 被 高麗菜的女裝 可愛死了", "probability": 1.0, "triggers": ["高麗菜女裝", "懷勳女裝"]},
                    {"reply": "%s 你是湊企鵝 你是湊企鵝 你是湊企鵝 你是誰呀？", "probability": 1.0, "triggers": ["湊企鵝"]},
                ],
                "sticker_replies": [
                    {
                        "sticker_id": 1493560382046867546,
                        "probability": 1.0,
                        "triggers": ["薯KI", "薯ki", "薯Ki", "薯kI", "薯\\ KI", "薯\\ Ki", "薯\\ kI"],
                    },
                ],
                "special_care": [
                    {"user_id": 870191937913774091, "reply": "# 羊 駝 病 毒", "is_media": False, "probability": 0.003},
                    {
                        "user_id": 271297517432340480,
                        "reply": "漢堡煎完沒，沒有還不趕快去煎",
                        "is_media": False,
                        "probability": 0.003,
                    },
                    {"user_id": 417680398211088384, "reply": "xiaoan_spam.png", "is_media": True, "probability": 0.003},
                ],
                "webhook_replies": [
                    {
                        "webhook_user_id": 1481816232712736810,
                        "channel_id": _LEGACY_WORKER_CHANNEL_ID,
                        "reply": "<:mo_what:1369323410521456662>",
                        "probability": 0.002,
                        "ignore_user_ids": [],
                    },
                ],
            },
        ),
        (
            "enrich",
            True,
            {
                "allowed_channel_ids": [
                    _LEGACY_OFFTOPIC_CHANNEL_ID,
                    _LEGACY_BOT_PLAYGROUND_CHANNEL_ID,
                    _LEGACY_COSPLAY_CHANNEL_ID,
                ],
                "online_remind_channel_id": _LEGACY_OFFTOPIC_CHANNEL_ID,
                "trigger_probability": 0.25,
                "online_remind_probability": 0.25,
            },
        ),
        (
            "record",
            True,
            {
                "output_channel_id": _LEGACY_WORKER_CHANNEL_ID,
                "drive_upload_enabled": True,
                "google_drive_folder_id": _LEGACY_CONFERENCE_FOLDER_ID,
                "auto_restart_minutes": 60,
            },
        ),
        ("custom", False, {}),
        ("halt", True, {}),
        ("cogupdate", False, {"enabled": False}),
        ("environment", False, {}),
    ]


def _import_legacy_json_data(conn: sa.Connection, legacy_guild_id: int, json_dir: Path) -> None:
    # 1. JSON/enrich.json (supports BOTH nested `datas` schema and legacy flat schema)
    enrich_data = _read_json_file(json_dir / "enrich.json")
    if isinstance(enrich_data, dict):
        for raw_uid, entry in enrich_data.items():
            if not isinstance(entry, dict) or not str(raw_uid).isdigit():
                continue
            uid = int(raw_uid)
            gender = str(entry.get("gender") or "Male")
            status = bool(entry.get("status", True))
            online_remind = bool(entry.get("online_remind", False))

            result = conn.execute(
                sa.text(
                    "INSERT INTO enrichprofile (guild_id, user_id, gender, status, online_remind) "
                    "VALUES (:gid, :uid, :gender, :status, :online_remind)"
                ),
                {
                    "gid": legacy_guild_id,
                    "uid": uid,
                    "gender": gender,
                    "status": status,
                    "online_remind": online_remind,
                },
            )
            profile_id = result.lastrowid

            personas_to_insert: list[dict[str, Any]] = []
            datas = entry.get("datas")
            if isinstance(datas, list):
                for item in datas:
                    if isinstance(item, dict) and item.get("name"):
                        personas_to_insert.append(
                            {
                                "name": str(item["name"]),
                                "avatar_b64": item.get("avatar"),
                                "custom_messages": item.get("custom_messages") or [],
                            }
                        )
            elif entry.get("name"):
                personas_to_insert.append(
                    {
                        "name": str(entry["name"]),
                        "avatar_b64": entry.get("avatar"),
                        "custom_messages": entry.get("custom_messages") or [],
                    }
                )

            for persona in personas_to_insert:
                conn.execute(
                    sa.text(
                        "INSERT INTO enrichpersona (profile_id, guild_id, name, avatar_b64, custom_messages_json) "
                        "VALUES (:pid, :gid, :name, :avatar_b64, :msgs)"
                    ),
                    {
                        "pid": profile_id,
                        "gid": legacy_guild_id,
                        "name": persona["name"],
                        "avatar_b64": persona["avatar_b64"],
                        "msgs": json.dumps(persona["custom_messages"], ensure_ascii=False),
                    },
                )

    # 2. JSON/webhook.json (import nested {uid: {cid: {name: {id, token}}}}, skip flat legacy entries)
    webhook_data = _read_json_file(json_dir / "webhook.json")
    if isinstance(webhook_data, dict):
        for raw_uid, channels_map in webhook_data.items():
            if not str(raw_uid).isdigit() or not isinstance(channels_map, dict):
                continue
            # Detect legacy flat schema `{ "id": ..., "token": ... }` lacking channel_id
            if "id" in channels_map and "token" in channels_map:
                logger.info("Skipping legacy flat webhook.json entry for user %s (lacks channel_id)", raw_uid)
                continue
            uid = int(raw_uid)
            for raw_cid, personas_map in channels_map.items():
                if not str(raw_cid).isdigit() or not isinstance(personas_map, dict):
                    continue
                cid = int(raw_cid)
                for persona_name, wh_info in personas_map.items():
                    if not isinstance(wh_info, dict):
                        continue
                    wh_id = wh_info.get("id")
                    wh_token = wh_info.get("token")
                    if wh_id is None or not wh_token:
                        continue
                    conn.execute(
                        sa.text(
                            "INSERT OR IGNORE INTO enrichwebhook "
                            "(guild_id, user_id, channel_id, persona_name, webhook_id, webhook_token) "
                            "VALUES (:gid, :uid, :cid, :pname, :wid, :wtoken)"
                        ),
                        {
                            "gid": legacy_guild_id,
                            "uid": uid,
                            "cid": cid,
                            "pname": str(persona_name),
                            "wid": int(wh_id),
                            "wtoken": str(wh_token),
                        },
                    )

    # 3. JSON/admin_remind.json (optional)
    admin_remind_data = _read_json_file(json_dir / "admin_remind.json")
    if isinstance(admin_remind_data, dict):
        user_ids = admin_remind_data.get("user_id")
        if isinstance(user_ids, list):
            for raw_uid in user_ids:
                if isinstance(raw_uid, int) or (isinstance(raw_uid, str) and raw_uid.isdigit()):
                    conn.execute(
                        sa.text("INSERT OR IGNORE INTO adminremindsubscriber (guild_id, user_id) VALUES (:gid, :uid)"),
                        {"gid": legacy_guild_id, "uid": int(raw_uid)},
                    )
        last_msg = admin_remind_data.get("last_message")
        parsed_last: Optional[datetime] = None
        if isinstance(last_msg, str) and last_msg.strip():
            try:
                dt = datetime.fromisoformat(last_msg.strip())
                if dt.tzinfo is not None:
                    parsed_last = dt.astimezone(timezone.utc).replace(tzinfo=None)
                else:
                    parsed_last = dt - timedelta(hours=8)
            except ValueError:
                parsed_last = None
        if parsed_last is not None:
            conn.execute(
                sa.text("INSERT OR REPLACE INTO adminremindstate (guild_id, last_reminded_at) VALUES (:gid, :ts)"),
                {"gid": legacy_guild_id, "ts": parsed_last},
            )


def upgrade() -> None:
    """Upgrade schema to multi-guild architecture and backfill legacy data."""
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    json_dir = _resolve_json_dir()
    legacy_guild_id = _resolve_legacy_guild_id()

    if _has_existing_db_rows(conn) and legacy_guild_id <= 0:
        raise RuntimeError(
            "Existing database rows were detected, but LEGACY_GUILD_ID is not set. "
            "Run `LEGACY_GUILD_ID=<your_primary_discord_guild_id> alembic upgrade head` to backfill existing data."
        )
    if legacy_guild_id <= 0 and _has_legacy_json_files(json_dir):
        logger.info(
            "Fresh database detected and LEGACY_GUILD_ID is not set; skipping legacy JSON backfill in %s.",
            json_dir,
        )

    if is_sqlite:
        conn.execute(sa.text("PRAGMA foreign_keys=OFF;"))

    try:
        # 1. Create new core, migrated JSON, and web session tables
        op.create_table(
            "guild",
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("icon_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("joined_at", sa.DateTime(), nullable=False),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("guild_id"),
        )
        op.create_index("ix_guild_is_active", "guild", ["is_active"], unique=False)

        op.create_table(
            "guildcoreconfig",
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("timezone", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="Asia/Taipei"),
            sa.Column("bot_playground_channel_id", sa.Integer(), nullable=True),
            sa.Column("admin_channel_id", sa.Integer(), nullable=True),
            sa.Column("channel_log_channel_id", sa.Integer(), nullable=True),
            sa.Column("worker_channel_id", sa.Integer(), nullable=True),
            sa.Column("offtopic_channel_id", sa.Integer(), nullable=True),
            sa.Column("test_channel_id", sa.Integer(), nullable=True),
            sa.Column("tts_channel_id", sa.Integer(), nullable=True),
            sa.Column("operator_role_ids_json", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="[]"),
            sa.Column("worker_role_ids_json", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="[]"),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("updated_by", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["guild_id"], ["guild.guild_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("guild_id"),
        )

        op.create_table(
            "guildmoduleconfig",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("module_key", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("config_json", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="{}"),
            sa.Column("updated_at", sa.DateTime(), nullable=False),
            sa.Column("updated_by", sa.Integer(), nullable=True),
            sa.ForeignKeyConstraint(["guild_id"], ["guild.guild_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("guild_id", "module_key", name="uq_guild_module"),
        )
        op.create_index("ix_guildmoduleconfig_guild_id", "guildmoduleconfig", ["guild_id"], unique=False)
        op.create_index("ix_guildmoduleconfig_module_key", "guildmoduleconfig", ["module_key"], unique=False)

        op.create_table(
            "enrichprofile",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("gender", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="Male"),
            sa.Column("status", sa.Boolean(), nullable=False, server_default=sa.true()),
            sa.Column("online_remind", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.ForeignKeyConstraint(["guild_id"], ["guild.guild_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("guild_id", "user_id", name="uq_enrichprofile_guild_user"),
        )
        op.create_index("ix_enrichprofile_guild_id", "enrichprofile", ["guild_id"], unique=False)
        op.create_index("ix_enrichprofile_user_id", "enrichprofile", ["user_id"], unique=False)

        op.create_table(
            "enrichpersona",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("profile_id", sa.Integer(), nullable=False),
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("avatar_b64", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("custom_messages_json", sqlmodel.sql.sqltypes.AutoString(), nullable=False, server_default="[]"),
            sa.ForeignKeyConstraint(["profile_id"], ["enrichprofile.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_enrichpersona_profile_id", "enrichpersona", ["profile_id"], unique=False)
        op.create_index("ix_enrichpersona_guild_id", "enrichpersona", ["guild_id"], unique=False)

        op.create_table(
            "enrichwebhook",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("channel_id", sa.Integer(), nullable=False),
            sa.Column("persona_name", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("webhook_id", sa.Integer(), nullable=False),
            sa.Column("webhook_token", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.ForeignKeyConstraint(
                ["guild_id"],
                ["guild.guild_id"],
                name="fk_enrichwebhook_guild_id",
                ondelete="CASCADE",
            ),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint(
                "guild_id",
                "user_id",
                "channel_id",
                "persona_name",
                name="uq_enrichwebhook_guild_user_channel_persona",
            ),
        )
        op.create_index("ix_enrichwebhook_guild_id", "enrichwebhook", ["guild_id"], unique=False)
        op.create_index("ix_enrichwebhook_user_id", "enrichwebhook", ["user_id"], unique=False)
        op.create_index("ix_enrichwebhook_channel_id", "enrichwebhook", ["channel_id"], unique=False)

        op.create_table(
            "adminremindsubscriber",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.ForeignKeyConstraint(["guild_id"], ["guild.guild_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("guild_id", "user_id", name="uq_adminremind_guild_user"),
        )
        op.create_index("ix_adminremindsubscriber_guild_id", "adminremindsubscriber", ["guild_id"], unique=False)
        op.create_index("ix_adminremindsubscriber_user_id", "adminremindsubscriber", ["user_id"], unique=False)

        op.create_table(
            "adminremindstate",
            sa.Column("guild_id", sa.Integer(), nullable=False),
            sa.Column("last_reminded_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["guild_id"], ["guild.guild_id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("guild_id"),
        )

        op.create_table(
            "websession",
            sa.Column("session_id_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("username", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("global_name", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("avatar_hash", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("access_token_enc", sqlmodel.sql.sqltypes.AutoString(), nullable=False),
            sa.Column("refresh_token_enc", sqlmodel.sql.sqltypes.AutoString(), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("session_id_hash"),
        )
        op.create_index("ix_websession_user_id", "websession", ["user_id"], unique=False)
        op.create_index("ix_websession_expires_at", "websession", ["expires_at"], unique=False)

        # 2. Seed Guild(LEGACY_GUILD_ID) FIRST before any FK-constrained rows
        now = _utc_now_naive()
        if legacy_guild_id > 0:
            conn.execute(
                sa.text(
                    "INSERT INTO guild (guild_id, name, icon_hash, is_active, joined_at, updated_at) "
                    "VALUES (:gid, :name, NULL, 1, :now, :now)"
                ),
                {"gid": legacy_guild_id, "name": "Legacy Primary Guild", "now": now},
            )

        # 3. Batch-alter the 7 existing tables with guild_id and composite constraints
        # 3a. commendation
        with op.batch_alter_table("commendation", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(sa.text("UPDATE commendation SET guild_id = :gid WHERE guild_id IS NULL"), {"gid": legacy_guild_id})
        conn.execute(
            sa.text(
                "UPDATE commendation SET amount = ("
                "SELECT SUM(c2.amount) FROM commendation AS c2 "
                "WHERE c2.guild_id = commendation.guild_id AND c2.user_id = commendation.user_id"
                ") WHERE id IN ("
                "SELECT MIN(id) FROM commendation GROUP BY guild_id, user_id HAVING COUNT(*) > 1"
                ")"
            )
        )
        conn.execute(sa.text("DELETE FROM commendation WHERE id NOT IN (SELECT MIN(id) FROM commendation GROUP BY guild_id, user_id)"))
        with op.batch_alter_table("commendation", recreate="always") as batch_op:
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_commendation_guild_id", ["guild_id"], unique=False)
            batch_op.create_unique_constraint("uq_commendation_guild_user", ["guild_id", "user_id"])

        # 3b. commandlog (guild_id stays nullable for global system tasks; shift Asia/Taipei -> UTC-naive by -8h)
        with op.batch_alter_table("commandlog", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
            batch_op.create_index("ix_commandlog_guild_id", ["guild_id"], unique=False)
            batch_op.create_index("ix_commandlog_guild_id_id", ["guild_id", "id"], unique=False)
        if legacy_guild_id > 0:
            conn.execute(
                sa.text("UPDATE commandlog SET guild_id = :gid WHERE guild_id IS NULL AND user_name != 'System'"),
                {"gid": legacy_guild_id},
            )
            conn.execute(sa.text("UPDATE commandlog SET time = datetime(time, '-8 hours')"))

        # 3c. lotto (drop old single-column UNIQUE on user_id; add composite UQ(guild_id, user_id))
        lotto_indexes = sa.inspect(conn).get_indexes("lotto")
        with op.batch_alter_table("lotto", recreate="always") as batch_op:
            for idx in lotto_indexes:
                if idx.get("unique") and idx.get("name"):
                    batch_op.drop_index(idx["name"])
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(sa.text("UPDATE lotto SET guild_id = :gid WHERE guild_id IS NULL"), {"gid": legacy_guild_id})
        with op.batch_alter_table("lotto", recreate="always") as batch_op:
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_lotto_guild_id", ["guild_id"], unique=False)
            batch_op.create_index("ix_lotto_user_id", ["user_id"], unique=False)
            batch_op.create_unique_constraint("uq_lotto_guild_user", ["guild_id", "user_id"])

        # 3d. omikujidraw
        with op.batch_alter_table("omikujidraw", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(sa.text("UPDATE omikujidraw SET guild_id = :gid WHERE guild_id IS NULL"), {"gid": legacy_guild_id})
        conn.execute(
            sa.text("DELETE FROM omikujidraw WHERE id NOT IN (SELECT MAX(id) FROM omikujidraw GROUP BY guild_id, user_id, draw_date)")
        )
        with op.batch_alter_table("omikujidraw", recreate="always") as batch_op:
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_omikujidraw_guild_id", ["guild_id"], unique=False)
            batch_op.create_unique_constraint("uq_omikuji_guild_user_date", ["guild_id", "user_id", "draw_date"])

        # 3e. scheduledmessage (backfill guild_id + shift Asia/Taipei local-naive to UTC-naive by -8h)
        with op.batch_alter_table("scheduledmessage", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(
                sa.text(
                    "UPDATE scheduledmessage SET guild_id = :gid, scheduled_at = datetime(scheduled_at, '-8 hours') WHERE guild_id IS NULL"
                ),
                {"gid": legacy_guild_id},
            )
        with op.batch_alter_table("scheduledmessage", recreate="always") as batch_op:
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_scheduledmessage_guild_id", ["guild_id"], unique=False)

        # 3f. userwebhookdata
        with op.batch_alter_table("userwebhookdata", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(
                sa.text("UPDATE userwebhookdata SET guild_id = :gid WHERE guild_id IS NULL"),
                {"gid": legacy_guild_id},
            )
        existing_uqs = {uq.get("name") for uq in sa.inspect(conn).get_unique_constraints("userwebhookdata")}
        with op.batch_alter_table("userwebhookdata", recreate="always") as batch_op:
            if "uq_user_channel" in existing_uqs:
                batch_op.drop_constraint("uq_user_channel", type_="unique")
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_userwebhookdata_guild_id", ["guild_id"], unique=False)
            batch_op.create_unique_constraint("uq_userwebhook_guild_user_channel", ["guild_id", "user_id", "channel_id"])

        # 3g. kickreservation (backfill guild_id + shift Asia/Taipei local-naive to UTC-naive by -8h)
        with op.batch_alter_table("kickreservation", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("guild_id", sa.Integer(), nullable=True))
        if legacy_guild_id > 0:
            conn.execute(
                sa.text(
                    "UPDATE kickreservation "
                    "SET guild_id = :gid, reservation_time = datetime(reservation_time, '-8 hours') "
                    "WHERE guild_id IS NULL"
                ),
                {"gid": legacy_guild_id},
            )
        with op.batch_alter_table("kickreservation", recreate="always") as batch_op:
            batch_op.alter_column("guild_id", existing_type=sa.Integer(), nullable=False)
            batch_op.create_index("ix_kickreservation_guild_id", ["guild_id"], unique=False)

        # 4. Seed LEGACY_GUILD_ID GuildCoreConfig, all 22 GuildModuleConfig rows, and JSON imports
        if legacy_guild_id > 0:
            conn.execute(
                sa.text(
                    "INSERT INTO guildcoreconfig ("
                    "guild_id, timezone, bot_playground_channel_id, admin_channel_id, channel_log_channel_id, "
                    "worker_channel_id, offtopic_channel_id, test_channel_id, tts_channel_id, "
                    "operator_role_ids_json, worker_role_ids_json, updated_at, updated_by"
                    ") VALUES ("
                    ":gid, 'Asia/Taipei', :playground, :admin_ch, :log_ch, "
                    ":worker_ch, :offtopic_ch, :test_ch, :tts_ch, "
                    ":op_roles, :worker_roles, :now, NULL"
                    ")"
                ),
                {
                    "gid": legacy_guild_id,
                    "playground": _LEGACY_BOT_PLAYGROUND_CHANNEL_ID,
                    "admin_ch": _LEGACY_ADMIN_CHANNEL_ID,
                    "log_ch": _LEGACY_CHANNEL_LOG_CHANNEL_ID,
                    "worker_ch": _LEGACY_WORKER_CHANNEL_ID,
                    "offtopic_ch": _LEGACY_OFFTOPIC_CHANNEL_ID,
                    "test_ch": _LEGACY_TEST_CHANNEL_ID,
                    "tts_ch": _LEGACY_TTS_CHANNEL_ID,
                    "op_roles": json.dumps([_LEGACY_DEVELOPER_ROLE_ID, _LEGACY_SOCIAL_MEDIA_MANAGER_ROLE_ID]),
                    "worker_roles": json.dumps([_LEGACY_WORKER_ROLE_ID]),
                    "now": now,
                },
            )

            for module_key, enabled, cfg_dict in _build_legacy_module_configs(json_dir):
                conn.execute(
                    sa.text(
                        "INSERT INTO guildmoduleconfig (guild_id, module_key, enabled, config_json, updated_at, updated_by) "
                        "VALUES (:gid, :mkey, :enabled, :cfg, :now, NULL)"
                    ),
                    {
                        "gid": legacy_guild_id,
                        "mkey": module_key,
                        "enabled": enabled,
                        "cfg": json.dumps(cfg_dict, ensure_ascii=False),
                        "now": now,
                    },
                )

            _import_legacy_json_data(conn, legacy_guild_id, json_dir)
    finally:
        if is_sqlite:
            conn.execute(sa.text("PRAGMA foreign_keys=ON;"))


def downgrade() -> None:
    """Downgrade from multi-guild schema back to single-guild revision e9e262a32c9a."""
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"

    if is_sqlite:
        conn.execute(sa.text("PRAGMA foreign_keys=OFF;"))

    try:
        # Reverse UTC-naive shift back to Asia/Taipei (+8 hours) before dropping guild_id
        conn.execute(sa.text("UPDATE kickreservation SET reservation_time = datetime(reservation_time, '+8 hours')"))
        conn.execute(sa.text("UPDATE scheduledmessage SET scheduled_at = datetime(scheduled_at, '+8 hours')"))
        conn.execute(sa.text("UPDATE commandlog SET time = datetime(time, '+8 hours')"))

        with op.batch_alter_table("kickreservation", recreate="always") as batch_op:
            batch_op.drop_index("ix_kickreservation_guild_id")
            batch_op.drop_column("guild_id")

        with op.batch_alter_table("userwebhookdata", recreate="always") as batch_op:
            batch_op.drop_constraint("uq_userwebhook_guild_user_channel", type_="unique")
            batch_op.drop_index("ix_userwebhookdata_guild_id")
            batch_op.drop_column("guild_id")
            batch_op.create_unique_constraint("uq_user_channel", ["user_id", "channel_id"])

        with op.batch_alter_table("scheduledmessage", recreate="always") as batch_op:
            batch_op.drop_index("ix_scheduledmessage_guild_id")
            batch_op.drop_column("guild_id")

        with op.batch_alter_table("omikujidraw", recreate="always") as batch_op:
            batch_op.drop_constraint("uq_omikuji_guild_user_date", type_="unique")
            batch_op.drop_index("ix_omikujidraw_guild_id")
            batch_op.drop_column("guild_id")

        conn.execute(sa.text("DELETE FROM lotto WHERE id NOT IN (SELECT MIN(id) FROM lotto GROUP BY user_id)"))
        with op.batch_alter_table("lotto", recreate="always") as batch_op:
            batch_op.drop_constraint("uq_lotto_guild_user", type_="unique")
            batch_op.drop_index("ix_lotto_guild_id")
            batch_op.drop_index("ix_lotto_user_id")
            batch_op.drop_column("guild_id")
            batch_op.create_index("ix_lotto_user_id", ["user_id"], unique=True)

        with op.batch_alter_table("commandlog", recreate="always") as batch_op:
            batch_op.drop_index("ix_commandlog_guild_id_id")
            batch_op.drop_index("ix_commandlog_guild_id")
            batch_op.drop_column("guild_id")

        with op.batch_alter_table("commendation", recreate="always") as batch_op:
            batch_op.drop_constraint("uq_commendation_guild_user", type_="unique")
            batch_op.drop_index("ix_commendation_guild_id")
            batch_op.drop_column("guild_id")

        op.drop_table("websession")
        op.drop_table("adminremindstate")
        op.drop_table("adminremindsubscriber")
        op.drop_table("enrichwebhook")
        op.drop_table("enrichpersona")
        op.drop_table("enrichprofile")
        op.drop_table("guildmoduleconfig")
        op.drop_table("guildcoreconfig")
        op.drop_table("guild")
    finally:
        if is_sqlite:
            conn.execute(sa.text("PRAGMA foreign_keys=ON;"))
