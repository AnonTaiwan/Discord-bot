import asyncio
import base64
import io
import json
import random
from typing import List, Optional

import aiohttp
import discord
from discord import Webhook
from discord.ext import commands

from internal import utils
from internal.guild_config import (
    config_store,
    is_developer,
    is_guild_admin,
    is_worker_async,
    require_module,
)
from internal.module_schemas import EnrichConfig
from model import enrich as enrich_model
from model.enrich import EnrichPersona

SAFE_ALLOWED_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True)
MAX_ATTACHMENT_BYTES_CAP = 25 * 1024 * 1024
MAX_EMBED_FIELDS = 25


class EnrichCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger("enrich")

    @commands.Cog.listener()
    async def on_ready(self):
        self.logger.info("EnrichCog is ready.")

    def __parse_custom_messages(self, persona: EnrichPersona) -> List[str]:
        try:
            parsed = json.loads(persona.custom_messages_json or "[]")
            if isinstance(parsed, list):
                return [str(m) for m in parsed if m]
        except Exception:
            pass
        return []

    def __get_messages(self, persona: EnrichPersona, gender: str) -> List[str]:
        if gender == "Female":
            choice = [
                "我完全同意老婆的看法",
                "既然老婆都這麼說了，那一定沒錯！",
                "(抱緊緊) 雖然我不懂，但我知道老婆說的一定是對的～",
                "無條件附議老婆！",
                "(點頭如搗蒜) 老婆說什麼就是什麼",
                "(蹭蹭) 我覺得老婆說得很對呀～",
                "(親一口) 蓋章確認！同意老婆的看法！",
                "老婆說得是！",
            ]
        else:
            choice = [
                "我完全同意老公的看法",
                "既然老公都這麼說了，那一定沒錯！",
                "(抱緊緊) 雖然我不懂，但我知道老公說的一定是對的～",
                "無條件附議老公！",
                "(點頭如搗蒜) 老公說什麼就是什麼",
                "(蹭蹭) 我覺得老公說得很對呀～",
                "(親一口) 蓋章確認！同意老公的看法！",
                "老公說得是！",
            ]

        choice.extend(self.__parse_custom_messages(persona))
        return choice

    def __online_remind_message(self, gender: str, user: discord.Member) -> List[str]:
        if gender == "Female":
            return [
                f"哇！是 {user.mention} 老婆上線啦！",
                f"{user.mention} 老婆回來了！歡迎回家～",
                f"{user.mention} 老婆上線啦！有什麼需要幫忙的嗎？",
            ]
        return [
            f"哇！是 {user.mention} 老公上線啦！",
            f"{user.mention} 老公回來了！歡迎回家～",
            f"{user.mention} 老公上線啦！有什麼需要幫忙的嗎？",
        ]

    @staticmethod
    def _build_files(attachments_data: Optional[List[tuple[str, bytes]]]) -> Optional[List[discord.File]]:
        if not attachments_data:
            return None
        return [discord.File(fp=io.BytesIO(data), filename=filename) for filename, data in attachments_data]

    async def __send_webhook(
        self,
        channel: discord.TextChannel,
        user_id: int,
        persona: EnrichPersona,
        mes: str,
        attachments_data: Optional[List[tuple[str, bytes]]] = None,
    ) -> None:
        guild_id = channel.guild.id
        cached = await asyncio.to_thread(enrich_model.get_webhook, guild_id, user_id, channel.id, persona.name)
        if cached is not None and cached.webhook_token:
            runtime = getattr(self.bot, "runtime", None)
            try:
                if runtime is not None:
                    session = await runtime.get_http_session()
                    webhook = Webhook.partial(cached.webhook_id, cached.webhook_token, session=session)
                    await webhook.send(
                        content=mes,
                        files=self._build_files(attachments_data),
                        allowed_mentions=SAFE_ALLOWED_MENTIONS,
                    )
                    return
                async with aiohttp.ClientSession() as session:
                    webhook = Webhook.partial(cached.webhook_id, cached.webhook_token, session=session)
                    await webhook.send(
                        content=mes,
                        files=self._build_files(attachments_data),
                        allowed_mentions=SAFE_ALLOWED_MENTIONS,
                    )
                    return
            except discord.NotFound:
                pass
            except discord.HTTPException as exc:
                if exc.status != 404:
                    raise

        webhook = await self.create_webhook(channel, user_id, persona)
        await webhook.send(
            content=mes,
            files=self._build_files(attachments_data),
            allowed_mentions=SAFE_ALLOWED_MENTIONS,
        )

    async def create_webhook(
        self,
        channel: discord.TextChannel,
        user_id: int,
        persona: EnrichPersona,
    ) -> discord.Webhook:
        await self.clean_webhook(channel)

        avatar_bytes = None
        if persona.avatar_b64:
            try:
                avatar_bytes = base64.b64decode(persona.avatar_b64)
            except Exception as e:
                self.logger.warning(f"無法解碼頭像，使用預設頭像：{e}")
                avatar_bytes = None

        webhook = await channel.create_webhook(name=persona.name, avatar=avatar_bytes, reason="用於 Enrich 功能")
        if webhook.token is not None:
            await asyncio.to_thread(
                enrich_model.upsert_webhook,
                guild_id=channel.guild.id,
                user_id=user_id,
                channel_id=channel.id,
                persona_name=persona.name,
                webhook_id=webhook.id,
                webhook_token=webhook.token,
            )
        return webhook

    async def clean_webhook(self, channel: discord.TextChannel) -> None:
        await utils.clean_webhook(channel, self.bot)

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.guild is None or message.author.bot:
            return
        if not isinstance(message.channel, discord.TextChannel):
            return
        guild_id = message.guild.id
        if not await config_store.is_module_enabled_async(guild_id, "enrich"):
            return

        cfg: EnrichConfig = await config_store.get_module_config_async(guild_id, "enrich")  # type: ignore[assignment]
        if message.channel.id not in cfg.allowed_channel_ids:
            return

        if random.random() > cfg.trigger_probability:
            return

        result = await asyncio.to_thread(enrich_model.get_profile_by_user, guild_id, message.author.id)
        if result is None or message.content is None:
            return

        profile, personas = result
        if not profile.status or not personas:
            return

        persona = random.choice(personas)
        choice = self.__get_messages(persona, profile.gender)
        mes = random.choice(choice)
        try:
            await self.__send_webhook(message.channel, message.author.id, persona, mes)
        except Exception as e:
            self.logger.error(f"發送 Enrich Webhook 失敗 (guild={guild_id}): {e}")

    @commands.Cog.listener()
    async def on_presence_update(self, before: discord.Member, after: discord.Member):
        if after.guild is None or after.bot:
            return
        if not (before.status == discord.Status.offline and after.status != discord.Status.offline):
            return
        guild_id = after.guild.id
        if not await config_store.is_module_enabled_async(guild_id, "enrich"):
            return

        cfg: EnrichConfig = await config_store.get_module_config_async(guild_id, "enrich")  # type: ignore[assignment]
        core_cfg = await config_store.get_core_config_async(guild_id)
        channel_id = cfg.online_remind_channel_id or core_cfg.offtopic_channel_id
        if channel_id is None:
            return

        channel = after.guild.get_channel(channel_id)
        if not isinstance(channel, discord.TextChannel):
            return

        if random.random() > cfg.online_remind_probability:
            return

        result = await asyncio.to_thread(enrich_model.get_profile_by_user, guild_id, after.id)
        if result is None:
            return

        profile, personas = result
        if not profile.online_remind or not profile.status or not personas:
            return

        persona = random.choice(personas)
        choice = self.__online_remind_message(profile.gender, after)
        mes = random.choice(choice)
        try:
            await self.__send_webhook(channel, after.id, persona, mes)
        except Exception as e:
            self.logger.error(f"發送 Enrich 上線提醒失敗 (guild={guild_id}): {e}")

    command_group = discord.SlashCommandGroup("enrich", "Enrich 相關指令")

    @command_group.command(name="send", description="透過 Enrich Webhook 發送訊息")
    @require_module("enrich")
    async def enrich_send(
        self,
        ctx: discord.ApplicationContext,
        content: discord.Option(str, "輸入要發送的訊息", default=None),  # type: ignore
        channel: discord.Option(discord.TextChannel, "選擇要發送的頻道", default=None),  # type: ignore
        file1: discord.Option(discord.Attachment, "選擇要發送的檔案", default=None),  # type: ignore
        file2: discord.Option(discord.Attachment, "選擇要發送的檔案", default=None),  # type: ignore
        file3: discord.Option(discord.Attachment, "選擇要發送的檔案", default=None),  # type: ignore
        user: discord.Option(discord.Member, "選擇使用者", default=None),  # type: ignore
        webhook_user: discord.Option(str, "選擇 Webhook 使用者", default=None),  # type: ignore
    ):
        if not await is_worker_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用 Enrich 發送訊息指令，但沒有權限。")
            return

        if user is not None and not is_guild_admin(ctx.author):
            await ctx.respond("❌ 你沒有權限為其他使用者發送 Enrich 訊息。", ephemeral=True)
            return

        target_channel = channel or ctx.channel
        if not isinstance(target_channel, discord.TextChannel) or target_channel.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能選擇此伺服器內的文字頻道。", ephemeral=True)
            return

        attachments = [f for f in [file1, file2, file3] if f is not None]
        if not (is_developer(ctx.author) or (isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator)):
            perms = target_channel.permissions_for(ctx.author)
            if not (perms.view_channel and perms.send_messages):
                await ctx.respond("❌ 你沒有權限查看或在此頻道發送訊息。", ephemeral=True)
                return
            if not perms.manage_webhooks:
                cfg: EnrichConfig = await config_store.get_module_config_async(ctx.guild.id, "enrich")  # type: ignore[assignment]
                if target_channel.id not in cfg.allowed_channel_ids:
                    await ctx.respond("❌ 你沒有此頻道的「管理 Webhook」權限，且此頻道未在 Enrich 允許清單內。", ephemeral=True)
                    return
            if attachments and not perms.attach_files:
                await ctx.respond("❌ 你沒有權限在此頻道附加檔案。", ephemeral=True)
                return

        max_attachment_bytes = min(ctx.guild.filesize_limit, MAX_ATTACHMENT_BYTES_CAP)
        for attachment in attachments:
            if attachment.size > max_attachment_bytes:
                limit_mb = max_attachment_bytes / (1024 * 1024)
                await ctx.respond(f"❌ 附件「{attachment.filename}」超過大小上限（{limit_mb:.1f} MB）。", ephemeral=True)
                return

        await ctx.defer(ephemeral=True)

        target_user_id = user.id if user is not None else ctx.author.id
        result = await asyncio.to_thread(enrich_model.get_profile_by_user, ctx.guild.id, target_user_id)
        if result is None:
            await ctx.followup.send("❌ 找不到對應的 Enrich 設定資料。", ephemeral=True)
            return

        profile, personas = result
        if not profile.status and not is_guild_admin(ctx.author):
            await ctx.followup.send("❌ 你的 Enrich 功能目前已關閉，無法發送訊息。", ephemeral=True)
            return

        if not personas:
            await ctx.followup.send("❌ 你沒有設定任何 Enrich Webhook 使用者資料，無法發送訊息。", ephemeral=True)
            return

        selected_persona: Optional[EnrichPersona] = None
        if webhook_user is not None:
            for p in personas:
                if webhook_user in p.name:
                    selected_persona = p
                    break
            if selected_persona is None:
                await ctx.followup.send("❌ 找不到指定的 Enrich Webhook 使用者，請確認名稱是否正確。", ephemeral=True)
                return
        else:
            selected_persona = random.choice(personas)

        attachments_data: Optional[List[tuple[str, bytes]]] = None
        if attachments:
            attachments_data = []
            try:
                for attachment in attachments:
                    file_data = await attachment.read()
                    attachments_data.append((attachment.filename, file_data))
            except Exception as e:
                self.logger.error(f"讀取 Enrich 附件失敗 (guild={ctx.guild.id})：{e}")
                await ctx.followup.send("❌ 無法讀取附件檔案，請稍後再試。", ephemeral=True)
                return

        if content is None and not attachments:
            choice = self.__get_messages(selected_persona, profile.gender)
            mes = random.choice(choice)
        else:
            mes = content or ""

        try:
            await self.__send_webhook(target_channel, target_user_id, selected_persona, mes, attachments_data)
        except discord.Forbidden as e:
            self.logger.warning(f"發送 Enrich Webhook 缺少權限 (guild={ctx.guild.id}, channel={target_channel.id})：{e}")
            await ctx.followup.send("❌ 機器人缺少管理 Webhook 或發送訊息的權限。", ephemeral=True)
            return
        except Exception as e:
            self.logger.error(f"透過指令發送 Enrich Webhook 失敗 (guild={ctx.guild.id})：{e}")
            await ctx.followup.send("❌ 發送 Webhook 訊息時發生錯誤，請稍後再試。", ephemeral=True)
            return

        await ctx.followup.send(f"✅ 已透過 Enrich Webhook 在 {target_channel.mention} 發送訊息。", ephemeral=True)
        self.logger.info(f"✅ {ctx.author.name} 透過 Enrich Webhook 在 {target_channel.name} 發送訊息。")

    @command_group.command(name="list", description="列出你的 Enrich Webhook 使用者")
    @require_module("enrich")
    async def enrich_list(self, ctx: discord.ApplicationContext):
        if not await is_worker_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用 Enrich 列出 Webhook 使用者指令，但沒有權限。")
            return

        await ctx.defer(ephemeral=True)

        result = await asyncio.to_thread(enrich_model.get_profile_by_user, ctx.guild.id, ctx.author.id)
        if result is None:
            await ctx.respond("❌ 你沒有設定任何 Enrich Webhook 使用者資料。", ephemeral=True)
            return

        _, personas = result
        if not personas:
            await ctx.respond("❌ 你沒有設定任何 Enrich Webhook 使用者資料。", ephemeral=True)
            return

        embed = discord.Embed(title="你的 Enrich Webhook 使用者列表", color=discord.Color.blue())
        display_personas = personas[: MAX_EMBED_FIELDS - 1] if len(personas) > MAX_EMBED_FIELDS else personas
        for p in display_personas:
            custom_msgs = self.__parse_custom_messages(p)
            embed.add_field(name=p.name, value=f"自訂訊息數量：{len(custom_msgs)}", inline=False)
        if len(personas) > MAX_EMBED_FIELDS:
            embed.add_field(
                name="其餘分身",
                value=f"另有 {len(personas) - len(display_personas)} 個分身未顯示。",
                inline=False,
            )

        await ctx.respond(embed=embed, ephemeral=True)

    @command_group.command(name="change-status", description="切換成員的 Enrich 啟用狀態")
    @require_module("enrich")
    async def enrich_change_status(self, ctx: discord.ApplicationContext, member: discord.Member):
        if not is_developer(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用 Enrich Change Status 指令，但沒有權限。")
            return

        await ctx.defer(ephemeral=True)
        result = await asyncio.to_thread(enrich_model.get_profile_by_user, ctx.guild.id, member.id)
        if result is None:
            await ctx.respond(f"❌ <@{member.id}> 尚未建立 Enrich 資料。", ephemeral=True)
            return

        profile, _ = result
        new_status = not profile.status
        await asyncio.to_thread(enrich_model.update_profile_flags, ctx.guild.id, member.id, status=new_status)
        if new_status:
            await ctx.respond(f"✅ 已開啟 <@{member.id}> 的 Enrich 功能。", ephemeral=True)
        else:
            await ctx.respond(f"✅ 已關閉 <@{member.id}> 的 Enrich 功能。", ephemeral=True)

    @command_group.command(name="change-online-remind", description="切換成員的上線提醒")
    @require_module("enrich")
    async def enrich_change_online_remind(self, ctx: discord.ApplicationContext, member: discord.Member):
        if not is_developer(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用 Enrich Change Online Remind 指令，但沒有權限。")
            return

        await ctx.defer(ephemeral=True)
        result = await asyncio.to_thread(enrich_model.get_profile_by_user, ctx.guild.id, member.id)
        if result is None:
            await ctx.respond(f"❌ <@{member.id}> 尚未建立 Enrich 資料。", ephemeral=True)
            return

        profile, _ = result
        new_remind = not profile.online_remind
        await asyncio.to_thread(enrich_model.update_profile_flags, ctx.guild.id, member.id, online_remind=new_remind)
        if new_remind:
            await ctx.respond(f"✅ 已開啟 <@{member.id}> 的 Enrich 上線提醒。", ephemeral=True)
        else:
            await ctx.respond(f"✅ 已關閉 <@{member.id}> 的 Enrich 上線提醒。", ephemeral=True)


def setup(bot: commands.Bot):
    bot.add_cog(EnrichCog(bot))
