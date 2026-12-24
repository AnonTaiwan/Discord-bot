import asyncio
from datetime import datetime

import aiohttp
import discord
from discord import Webhook
from discord.ext import commands, tasks

from internal import utils
from internal.guild_config import (
    config_store,
    from_guild_local,
    is_developer,
    require_module,
    utc_now_naive,
)
from internal.module_schemas import SayConfig
from model import say, user_webhook

SAFE_ALLOWED_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)


async def _quick_message_autocomplete(ctx: discord.AutocompleteContext) -> list[str]:
    guild_id = ctx.interaction.guild_id
    if guild_id is None or not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "say"):
        return []
    cfg: SayConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "say")  # type: ignore[assignment]
    query = (ctx.value or "").lower()
    matches = [msg for msg in cfg.quick_messages if query in msg.lower()]
    return matches[:25]


class Say(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/say.py: 日誌系統初始化完成")
        if self.bot.is_ready() and not self.check_scheduled_messages.is_running():
            self.check_scheduled_messages.start()

    def cog_unload(self):
        self.check_scheduled_messages.cancel()

    def _has_permission(self, ctx: discord.ApplicationContext) -> bool:
        return is_developer(ctx.author)

    @commands.Cog.listener()
    async def on_ready(self):
        if not self.check_scheduled_messages.is_running():
            self.check_scheduled_messages.start()
            self.logger.info("已啟動排程訊息檢查任務")

    @discord.slash_command(name="say", description="使用機器人傳送訊息")
    @require_module("say")
    async def say(
        self,
        ctx: discord.ApplicationContext,
        message: discord.Option(str, description="輸入訊息", required=False),  # type: ignore
        reply: discord.Option(str, description="選擇要回覆的訊息 ID", required=False, default=None),  # type: ignore
        channel: discord.Option(discord.TextChannel, description="選擇頻道", required=False),  # type: ignore
        quick_message: discord.Option(
            str,
            description="選擇預設訊息",
            required=False,
            autocomplete=_quick_message_autocomplete,
        ),  # type: ignore
        member: discord.Option(discord.Member, description="選擇發言的人", required=False),  # type: ignore
    ):
        if not self._has_permission(ctx):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        if channel and channel.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能指定本伺服器的頻道。", ephemeral=True)
            return

        if member and member.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能指定本伺服器的成員。", ephemeral=True)
            return

        if not (quick_message or message):
            await ctx.respond("❌ 請至少選擇預設訊息或自訂訊息其中一個。", ephemeral=True)
            return

        if quick_message and message:
            await ctx.respond("❌ 只能選擇預設訊息或自訂訊息其中一個。", ephemeral=True)
            return

        if reply is not None and member is not None:
            await ctx.respond("❌ 只能選擇 reply 或者 member 其中一個。", ephemeral=True)
            return

        content = message if message else quick_message
        if len(content) > 2000:
            await ctx.respond("❌ 訊息長度不能超過 2000 個字元。", ephemeral=True)
            return

        target_channel = channel if channel is not None else ctx.channel

        try:
            if reply is not None:
                try:
                    reply_id = int(reply)
                except ValueError:
                    await ctx.respond("❌ 回覆的訊息 ID 格式無效。", ephemeral=True)
                    return

                await ctx.defer(ephemeral=True)
                msg = await target_channel.fetch_message(reply_id)
                await msg.reply(content)
                if msg.channel != ctx.channel:
                    await ctx.followup.send("✅ 已成功回覆訊息。", ephemeral=True)
                else:
                    await ctx.delete()
                return

            if member is not None:
                await ctx.defer(ephemeral=True)
                webhook_data = await asyncio.to_thread(user_webhook.get_webhook_data, ctx.guild.id, member.id, target_channel.id)

                name = member.display_name
                avatar_bytes = await member.display_avatar.read()

                if (
                    webhook_data is None
                    or not webhook_data.webhook_token
                    or not await utils.is_webhook_available(webhook_data.webhook_id, self.bot)
                    or webhook_data.name != name
                    or webhook_data.icon != avatar_bytes
                ):
                    webhook_id, webhook_token = await utils.create_webhook(target_channel, member.id, bot=self.bot)
                    if webhook_id is None or webhook_token is None:
                        await ctx.followup.send("❌ 無法建立 Webhook，請確認權限或成員設定。", ephemeral=True)
                        return
                    await asyncio.to_thread(
                        user_webhook.update_user_webhook,
                        ctx.guild.id,
                        member.id,
                        target_channel.id,
                        webhook_id,
                        webhook_token,
                        name,
                        avatar_bytes,
                    )
                else:
                    webhook_id, webhook_token = webhook_data.webhook_id, webhook_data.webhook_token

                runtime = getattr(self.bot, "runtime", None)
                if runtime is not None:
                    session = await runtime.get_http_session()
                    webhook = Webhook.partial(webhook_id, webhook_token, session=session)
                    await webhook.send(content=content, allowed_mentions=SAFE_ALLOWED_MENTIONS)
                else:
                    async with aiohttp.ClientSession() as session:
                        webhook = Webhook.partial(webhook_id, webhook_token, session=session)
                        await webhook.send(content=content, allowed_mentions=SAFE_ALLOWED_MENTIONS)

                await ctx.followup.send(f"✅ 已成功在 {target_channel.mention} 傳送訊息。", ephemeral=True)
                return

            await ctx.defer(ephemeral=True)
            await target_channel.send(content)
            if target_channel != ctx.channel:
                await ctx.followup.send(f"✅ 已成功在 {target_channel.mention} 傳送訊息。", ephemeral=True)
            else:
                await ctx.delete()
        except Exception as e:
            self.logger.error(f"在頻道 {target_channel.id} 傳送訊息時發生錯誤：{e}")
            if not ctx.response.is_done():
                await ctx.respond("❌ 發生錯誤，無法傳送訊息。", ephemeral=True)
            else:
                await ctx.followup.send("❌ 發生錯誤，無法傳送訊息。", ephemeral=True)

    @discord.slash_command(name="schedule", description="使用機器人排程傳送訊息")
    @require_module("say")
    async def schedule(
        self,
        ctx: discord.ApplicationContext,
        message: discord.Option(str, description="輸入訊息", required=True),  # type: ignore
        time: discord.Option(str, description="輸入時間（格式：YYYY-MM-DD HH:MM）", required=True),  # type: ignore
        channel: discord.Option(discord.TextChannel, description="選擇頻道", required=False),  # type: ignore
    ):
        if not self._has_permission(ctx):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        if channel and channel.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能指定本伺服器的頻道。", ephemeral=True)
            return

        if len(message) > 2000:
            await ctx.respond("❌ 訊息長度不能超過 2000 個字元。", ephemeral=True)
            return

        core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
        try:
            parsed_local = datetime.strptime(time, "%Y-%m-%d %H:%M")
        except ValueError:
            await ctx.respond("❌ 時間格式錯誤，請使用 YYYY-MM-DD HH:MM 格式。", ephemeral=True)
            return

        scheduled_utc = from_guild_local(parsed_local, core_cfg.timezone)
        if scheduled_utc <= utc_now_naive():
            await ctx.respond("❌ 輸入的時間必須在未來。", ephemeral=True)
            return

        target_channel = channel if channel is not None else ctx.channel

        await asyncio.to_thread(
            say.add_schedule,
            guild_id=ctx.guild.id,
            message=message,
            channel_id=target_channel.id,
            scheduled_at=scheduled_utc,
        )
        await ctx.respond(
            f"✅ 已成功排程訊息將於 {time} ({core_cfg.timezone}) 在 {target_channel.mention} 傳送。",
            ephemeral=True,
        )

    @tasks.loop(seconds=15)
    async def check_scheduled_messages(self):
        if not self.bot.is_ready():
            return

        now = utc_now_naive()
        due = await asyncio.to_thread(say.get_due_scheduled, now)

        if not due:
            return

        for item in due:
            if item.id is None:
                continue
            try:
                if not await asyncio.to_thread(config_store.is_module_enabled, item.guild_id, "say"):
                    await asyncio.to_thread(say.claim_schedule_by_id, item.id)
                    self.logger.info(f"伺服器 {item.guild_id} 未啟用 say 模組，略過排程訊息 ID {item.id}")
                    continue

                guild = self.bot.get_guild(item.guild_id)
                if guild is None or getattr(guild, "unavailable", False):
                    self.logger.warning(f"伺服器 {item.guild_id} 暫時無法存取，稍後重試排程訊息 ID {item.id}")
                    continue

                channel = guild.get_channel_or_thread(item.channel_id)
                if channel is None or not isinstance(channel, discord.abc.Messageable):
                    await asyncio.to_thread(say.claim_schedule_by_id, item.id)
                    self.logger.error(f"無法在伺服器 {item.guild_id} 找到可發送訊息的頻道或討論串 ID {item.channel_id} 傳送排程訊息")
                    continue

                claimed = await asyncio.to_thread(say.claim_schedule_by_id, item.id)
                if claimed is None:
                    continue

                await channel.send(claimed.message, allowed_mentions=SAFE_ALLOWED_MENTIONS)
                self.logger.info(f"已成功在伺服器 {claimed.guild_id} 頻道 {channel.id} 傳送排程訊息")
            except Exception as e:
                self.logger.error(f"處理伺服器 {item.guild_id} 排程訊息 ID {item.id} 時發生錯誤：{e}")


def setup(bot: commands.Bot):
    bot.add_cog(Say(bot))
