import asyncio
from datetime import timedelta

import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import (
    config_store,
    is_developer,
    require_module,
    utc_now_naive,
)
from internal.module_schemas import AdminRemindConfig
from model import admin_remind as admin_remind_model


class AdminRemind(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self._guild_locks: dict[int, asyncio.Lock] = {}
        self.logger.info("cog/admin_remind.py: 日誌系統初始化完成")

    def _get_guild_lock(self, guild_id: int) -> asyncio.Lock:
        lock = self._guild_locks.get(guild_id)
        if lock is None:
            lock = asyncio.Lock()
            self._guild_locks[guild_id] = lock
        return lock

    async def create_webhook(self, channel: discord.TextChannel, user: discord.Member | discord.User) -> discord.Webhook:
        await utils.clean_webhook(channel, self.bot)
        name = user.display_name
        try:
            avatar_bytes = await user.display_avatar.read()
            return await channel.create_webhook(name=name, avatar=avatar_bytes, reason="用於管理員提醒")
        except Exception as e:
            self.logger.warning(f"無法下載頭像，使用預設頭像：{e}")
            return await channel.create_webhook(name=name, reason="用於管理員提醒")

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None or message.author.bot or message.webhook_id is not None:
            return

        guild_id = message.guild.id
        if not await config_store.is_module_enabled_async(guild_id, "admin_remind"):
            return

        cfg: AdminRemindConfig = await config_store.get_module_config_async(guild_id, "admin_remind")  # type: ignore[assignment]
        core_cfg = await config_store.get_core_config_async(guild_id)
        target_channel_id = cfg.channel_id or core_cfg.admin_channel_id
        if target_channel_id is None or message.channel.id != target_channel_id:
            return

        if not isinstance(message.channel, discord.TextChannel):
            return

        async with self._get_guild_lock(guild_id):
            subscribers = await asyncio.to_thread(admin_remind_model.list_subscribers, guild_id)
            if not subscribers:
                return

            now = utc_now_naive()
            last_reminded = await asyncio.to_thread(admin_remind_model.get_last_reminded_at, guild_id)
            cooldown = timedelta(minutes=cfg.cooldown_minutes)
            should_send = last_reminded is None or (now - last_reminded) >= cooldown

            if not should_send:
                return

            webhook = None
            try:
                webhook = await self.create_webhook(message.channel, message.author)
                mentions = " ".join(f"<@{user_id}>" for user_id in subscribers)
                has_rich_media = bool(message.attachments or message.embeds or message.stickers)
                combined_content = f"{message.content}\n\n{mentions}" if message.content else mentions
                preserve_original = has_rich_media or len(combined_content) > 2000
                content = f"{mentions}\n{message.jump_url}" if preserve_original else combined_content
                allowed_mentions = discord.AllowedMentions(
                    everyone=False,
                    roles=False,
                    users=[discord.Object(id=uid) for uid in subscribers],
                )
                sent_msg = await webhook.send(content, allowed_mentions=allowed_mentions, wait=True)
                if sent_msg is not None:
                    await asyncio.to_thread(admin_remind_model.set_last_reminded_at, guild_id, now)
                    if not preserve_original:
                        try:
                            await message.delete()
                        except Exception as del_err:
                            self.logger.warning(f"刪除原訊息失敗：{del_err}")
            except Exception as e:
                self.logger.error(f"發送管理員提醒 webhook 失敗 (guild={guild_id})：{e}")
            finally:
                if webhook is not None:
                    try:
                        await webhook.delete(reason="提醒發送完畢，清理 webhook")
                    except Exception:
                        pass

    @discord.slash_command(name="toggle-admin-remind", description="啟用/停用管理員提醒")
    @require_module("admin_remind")
    async def toggle_admin_remind(self, ctx: discord.ApplicationContext):
        if not is_developer(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試切換管理員提醒，但沒有權限。")
            return

        subscribed = await asyncio.to_thread(admin_remind_model.toggle_subscriber, ctx.guild.id, ctx.author.id)
        if subscribed:
            await ctx.respond("✅ 你已啟用管理員提醒。", ephemeral=True)
            self.logger.info(f"{ctx.author.name} 在伺服器 {ctx.guild.id} 啟用管理員提醒")
        else:
            await ctx.respond("✅ 你已停用管理員提醒。", ephemeral=True)
            self.logger.info(f"{ctx.author.name} 在伺服器 {ctx.guild.id} 停用管理員提醒")


def setup(bot: commands.Bot):
    bot.add_cog(AdminRemind(bot))
