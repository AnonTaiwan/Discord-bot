import asyncio
import random
from typing import Optional

import aiohttp
import discord
from discord import Webhook
from discord.ext import commands
from pypinyin import Style, lazy_pinyin

from internal import utils
from internal.guild_config import GuildCoreConfigData, config_store, validate_static_basename
from internal.module_schemas import AutoReplyConfig
from model import user_webhook

SAFE_ALLOWED_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)


class AutoReply(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/auto_reply.py: 日誌系統初始化完成")

    def __ignore_message(
        self,
        message: discord.Message,
        cfg: AutoReplyConfig,
        core_cfg: GuildCoreConfigData,
    ) -> bool:
        if self.bot.user is not None and message.author.id == self.bot.user.id:
            return True
        if message.channel.id in cfg.ignored_channel_ids:
            return True
        if core_cfg.tts_channel_id is not None and message.channel.id == core_cfg.tts_channel_id:
            return True
        return False

    async def __resolve_guild_sticker(
        self,
        guild: discord.Guild,
        sticker_id: int,
    ) -> discord.GuildSticker:
        sticker = discord.utils.get(guild.stickers, id=sticker_id)
        if sticker is not None:
            return sticker
        return await guild.fetch_sticker(sticker_id)

    async def __send_message(
        self,
        message: discord.Message,
        reply_msg: str | int,
        replied: bool = False,
        is_sticker: bool = False,
        webhook_user_id: Optional[int] = None,
    ) -> None:
        if message.guild is None:
            return

        if message.reference is not None and not replied and webhook_user_id is None and message.reference.message_id is not None:
            try:
                ref_msg = await message.channel.fetch_message(message.reference.message_id)
                if self.bot.user is not None and ref_msg.author.id == self.bot.user.id:
                    return

                if is_sticker:
                    sticker_id = int(reply_msg)
                    sticker = await self.__resolve_guild_sticker(message.guild, sticker_id)
                    await ref_msg.reply(stickers=[sticker], allowed_mentions=SAFE_ALLOWED_MENTIONS)
                else:
                    await ref_msg.reply(str(reply_msg), allowed_mentions=SAFE_ALLOWED_MENTIONS)
                return
            except Exception as e:
                self.logger.error(f"無法取得引用訊息：{e}")

        try:
            if webhook_user_id is not None and not message.author.bot and isinstance(message.channel, discord.TextChannel):
                guild_id = message.guild.id
                webhook_data = await asyncio.to_thread(user_webhook.get_webhook_data, guild_id, webhook_user_id, message.channel.id)

                if (
                    webhook_data is None
                    or not webhook_data.webhook_token
                    or not await utils.is_webhook_available(webhook_data.webhook_id, self.bot)
                ):
                    webhook_id, webhook_token = await utils.create_webhook(message.channel, webhook_user_id, bot=self.bot)
                    if webhook_id is None or webhook_token is None:
                        return
                    await asyncio.to_thread(
                        user_webhook.update_user_webhook,
                        guild_id,
                        webhook_user_id,
                        message.channel.id,
                        webhook_id,
                        webhook_token,
                    )
                else:
                    webhook_id, webhook_token = webhook_data.webhook_id, webhook_data.webhook_token

                runtime = getattr(self.bot, "runtime", None)
                if runtime is not None:
                    session = await runtime.get_http_session()
                    webhook = Webhook.partial(webhook_id, webhook_token, session=session)
                    await webhook.send(content=str(reply_msg), allowed_mentions=SAFE_ALLOWED_MENTIONS)
                else:
                    async with aiohttp.ClientSession() as session:
                        webhook = Webhook.partial(webhook_id, webhook_token, session=session)
                        await webhook.send(content=str(reply_msg), allowed_mentions=SAFE_ALLOWED_MENTIONS)
                return
        except Exception as e:
            self.logger.error(f"無法發送 Webhook 訊息：{e}")

        try:
            if is_sticker:
                sticker_id = int(reply_msg)
                sticker = await self.__resolve_guild_sticker(message.guild, sticker_id)
                await message.channel.send(stickers=[sticker], allowed_mentions=SAFE_ALLOWED_MENTIONS)
            elif webhook_user_id is None:
                await message.channel.send(str(reply_msg), allowed_mentions=SAFE_ALLOWED_MENTIONS)
        except Exception as e:
            self.logger.error(f"無法發送訊息：{e}")

    async def __special_care(self, message: discord.Message, cfg: AutoReplyConfig) -> None:
        for rule in cfg.special_care:
            if message.author.id == rule.user_id and random.random() <= rule.probability:
                try:
                    if rule.is_media:
                        media_path = validate_static_basename(rule.reply, utils.STATIC_DIR)
                        if not media_path.is_file():
                            self.logger.warning(f"特殊關懷靜態媒體檔案不存在：{media_path.name}")
                            continue
                        await message.channel.send(file=discord.File(media_path), allowed_mentions=SAFE_ALLOWED_MENTIONS)
                    else:
                        await message.channel.send(rule.reply, allowed_mentions=SAFE_ALLOWED_MENTIONS)
                except ValueError as ve:
                    self.logger.warning(f"略過不安全的靜態媒體路徑 ({rule.reply}): {ve}")
                except Exception as e:
                    self.logger.error(f"無法發送特殊關懷訊息：{e}")

    @staticmethod
    def _to_pinyin(text: str) -> str:
        return "".join(lazy_pinyin(text, style=Style.TONE2, tone_sandhi=True, neutral_tone_with_five=True))

    @commands.Cog.listener()
    async def on_ready(self):
        pass

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None:
            return
        guild_id = message.guild.id
        if not await config_store.is_module_enabled_async(guild_id, "auto_reply"):
            return

        cfg: AutoReplyConfig = await config_store.get_module_config_async(guild_id, "auto_reply")  # type: ignore[assignment]
        core_cfg = await config_store.get_core_config_async(guild_id)
        if self.__ignore_message(message, cfg, core_cfg):
            return

        await self.__special_care(message, cfg)

        content = message.content or ""
        has_triggers = bool(content) and bool(cfg.replies or cfg.tagged_replies or cfg.sticker_replies)
        if has_triggers and not content.isascii():
            if len(content) > 200:
                content_pinyin = await asyncio.to_thread(self._to_pinyin, content)
            else:
                content_pinyin = self._to_pinyin(content)
        else:
            content_pinyin = ""
        replied = False

        for rule in cfg.replies:
            for match_str in rule.triggers:
                if (match_str in content_pinyin or match_str in content) and random.random() <= rule.probability:
                    await self.__send_message(message, rule.reply, replied)
                    replied = True
                    break

        ref_author_mention: Optional[str] = None
        ref_fetched = False
        for rule in cfg.tagged_replies:
            for match_str in rule.triggers:
                if (match_str in content_pinyin or match_str in content) and random.random() <= rule.probability:
                    if not ref_fetched:
                        ref_fetched = True
                        if message.reference is not None and message.reference.message_id is not None:
                            try:
                                ref_msg = await message.channel.fetch_message(message.reference.message_id)
                                ref_author_mention = ref_msg.author.mention
                            except Exception:
                                ref_author_mention = None
                    target_mention = ref_author_mention or message.author.mention
                    if "%s" in rule.reply:
                        formatted = rule.reply.replace("%s", target_mention, 1)
                    else:
                        formatted = f"{target_mention} {rule.reply}"
                    await self.__send_message(message, formatted, True)
                    replied = True
                    break

        for rule in cfg.sticker_replies:
            for match_str in rule.triggers:
                if (match_str in content_pinyin or match_str in content) and random.random() <= rule.probability:
                    await self.__send_message(message, rule.sticker_id, replied, is_sticker=True)
                    replied = True
                    break

        for rule in cfg.webhook_replies:
            if (
                message.channel.id == rule.channel_id
                and random.random() <= rule.probability
                and message.author.id not in rule.ignore_user_ids
            ):
                await self.__send_message(message, rule.reply, True, webhook_user_id=rule.webhook_user_id)
                replied = True
                break


def setup(bot: commands.Bot):
    bot.add_cog(AutoReply(bot))
