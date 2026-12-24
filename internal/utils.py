import json
import logging
from datetime import time, timedelta, timezone
from pathlib import Path
from typing import Optional

import discord
from discord.ext import commands

from internal import config
from internal.discord_guards import (
    is_developer,
    is_guild_admin,
    is_in_bot_playground,
    is_operator,
    is_unlimited,
    is_worker,
)

# 預設時區設定（僅作為排程基底與 fallback，各伺服器時區請由 GuildCoreConfig.timezone 讀取）

TIME_ZONE = timezone(timedelta(hours=8))

# 常用排程時間設定

MIDNIGHT = [time(hour=0, minute=0, second=0, tzinfo=TIME_ZONE)]
MORNING = [time(hour=9, minute=0, second=0, tzinfo=TIME_ZONE)]

# 專案路徑

# When placed under internal/, ROOT_DIR should be repository root
ROOT_DIR = Path(__file__).resolve().parents[1]
LOGS_DIR = ROOT_DIR / "logs"
JSON_DIR = ROOT_DIR / "JSON"
STATIC_DIR = ROOT_DIR / "static"
TMP_DIR = ROOT_DIR / "tmp"

# Bot 相關配置


def load_config():
    global DEVELOPER, BOT_TOKEN
    global GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN

    cfg = config.CONFIG

    DEVELOPER = cfg.discord.developer_ids
    BOT_TOKEN = cfg.discord.token
    GOOGLE_CLIENT_ID = cfg.google.google_client_id
    GOOGLE_CLIENT_SECRET = cfg.google.google_client_secret
    GOOGLE_REFRESH_TOKEN = cfg.google.google_refresh_token


DEVELOPER = []
BOT_TOKEN = ""
GOOGLE_CLIENT_ID = ""
GOOGLE_CLIENT_SECRET = ""
GOOGLE_REFRESH_TOKEN = ""

load_config()

# 通用函數


def get_logger(name: str) -> logging.Logger:
    """獲取 logger。設定集中在 bot.py 處理，此處僅回傳以避免重複配置引起的資源洩漏。"""
    return logging.getLogger(name)


# 向下相容別名（委派至 guild-aware 權限輔助函式）
is_admin = is_guild_admin

__all__ = [
    "TIME_ZONE",
    "MIDNIGHT",
    "MORNING",
    "ROOT_DIR",
    "LOGS_DIR",
    "JSON_DIR",
    "STATIC_DIR",
    "TMP_DIR",
    "DEVELOPER",
    "BOT_TOKEN",
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REFRESH_TOKEN",
    "load_config",
    "get_logger",
    "is_developer",
    "is_guild_admin",
    "is_admin",
    "is_operator",
    "is_worker",
    "is_in_bot_playground",
    "is_unlimited",
    "check_exist_or_create_json",
    "read_json",
    "write_json",
    "is_webhook_avaliable",
    "is_webhook_available",
    "clean_webhook",
    "create_webhook",
]


def check_exist_or_create_json(logger: logging.Logger, file: Path, default_content: dict | None = None):
    content = {} if default_content is None else default_content
    if not file.exists():
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "w", encoding="utf-8") as f:
            json.dump(content, f, ensure_ascii=False, indent=4)
        logger.info(f"{file} 不存在，已創建一個空的 {file}")
    else:
        logger.info(f"{file} 已存在")


def read_json(logger: logging.Logger, file: Path, default_content: dict | None = None) -> dict:
    fallback = {} if default_content is None else default_content
    with open(file, "r", encoding="utf-8") as f:
        try:
            content = json.load(f)
        except json.JSONDecodeError as e:
            logger.error(f"讀取 {file} 時發生錯誤：{e}")
            content = fallback
    return content


def write_json(logger: logging.Logger, file: Path, data: dict) -> bool:
    with open(file, "w", encoding="utf-8") as f:
        try:
            json.dump(data, f, ensure_ascii=False, indent=4)
            logger.info(f"已成功寫入 {file}")
            return True
        except Exception as e:
            logger.error(f"寫入 {file} 時發生錯誤：{e}")
            return False


async def is_webhook_avaliable(webhook_id: int, bot: commands.Bot) -> bool:
    try:
        _ = await bot.fetch_webhook(webhook_id)
        return True
    except Exception:
        return False


is_webhook_available = is_webhook_avaliable


async def clean_webhook(
    channel: discord.TextChannel,
    bot: Optional[commands.Bot] = None,
    *,
    max_keep: int = 9,
) -> None:
    """Delete oldest bot-owned webhooks in `channel` when webhook count exceeds `max_keep`.

    Strictly filters to webhooks created by this bot so third-party webhooks are never deleted.
    """
    if bot is not None:
        if bot.user is None:
            return
        bot_user_id: Optional[int] = bot.user.id
    else:
        me = getattr(getattr(channel, "guild", None), "me", None)
        bot_user_id = me.id if me is not None else None

    if bot_user_id is None:
        return

    webhooks = await channel.webhooks()
    if len(webhooks) <= max_keep:
        return

    excess = len(webhooks) - max_keep
    bot_owned = [w for w in webhooks if w.user is not None and w.user.id == bot_user_id]
    webhooks_to_delete = sorted(bot_owned, key=lambda w: w.created_at)[:excess]

    for webhook in webhooks_to_delete:
        try:
            await webhook.delete(reason="超過 Discord 限制，自動清除機器人自建 Webhook")
        except Exception:
            continue


async def create_webhook(
    channel: discord.TextChannel,
    member_id: int,
    bot: Optional[commands.Bot] = None,
):
    try:
        await clean_webhook(channel, bot=bot)
        member_data = channel.guild.get_member(member_id)
        if member_data is None:
            return None, None

        name = member_data.display_name
        avatar_bytes = None
        if member_data.display_avatar is not None:
            avatar_bytes = await member_data.display_avatar.read()
        webhook = await channel.create_webhook(name=name, avatar=avatar_bytes)
        return webhook.id, webhook.token
    except Exception as e:
        get_logger(__name__).error(f"建立 Webhook 失敗：{e}")
        return None, None
