import asyncio
import io
from typing import Optional

import chat_exporter
import discord
from discord.ext import commands

from internal import utils
from internal.guild_config import config_store, is_developer, is_operator_async, require_module
from internal.module_schemas import ManageConfig


def _has_channel_delete_permission(actor: discord.Member | discord.User, channel: discord.TextChannel) -> bool:
    if is_developer(actor):
        return True
    if not isinstance(actor, discord.Member):
        return False
    if actor.guild_permissions.administrator:
        return True
    perms = channel.permissions_for(actor)
    return bool(perms.view_channel and perms.manage_channels)


class CloseConfirmation(discord.ui.View):
    def __init__(
        self,
        bot: commands.Bot,
        channel: discord.TextChannel,
        requester_id: int,
        log_channel_id: Optional[int],
        tz_name: str = "Asia/Taipei",
    ):
        super().__init__(timeout=300)
        self.bot = bot
        self.channel = channel
        self.requester_id = requester_id
        self.log_channel_id = log_channel_id
        self.tz_name = tz_name
        self.logger = utils.get_logger(__name__)
        self._handled = False

    async def _check_authorized(self, interaction: discord.Interaction) -> bool:
        if (
            interaction.user is None
            or interaction.user.id != self.requester_id
            or not await is_operator_async(interaction.user)
            or not _has_channel_delete_permission(interaction.user, self.channel)
        ):
            await interaction.response.send_message("❌ 只有具備此頻道管理權限的發起者可以執行確認。", ephemeral=True)
            return False
        return True

    async def record_channel_message(self, channel: discord.TextChannel) -> bool:
        """在指定紀錄頻道備份聊天紀錄；回傳是否成功完成備份。"""
        if self.log_channel_id is None:
            self.logger.warning(f"伺服器 {channel.guild.id} 尚未設定頻道紀錄頻道，取消刪除備份。")
            return False

        channel_log_channel = self.bot.get_channel(self.log_channel_id)
        if not isinstance(channel_log_channel, discord.TextChannel) or channel_log_channel.guild.id != channel.guild.id:
            self.logger.warning(f"找不到有效的頻道紀錄頻道 (id={self.log_channel_id}, guild={channel.guild.id})")
            return False

        transcript = await chat_exporter.export(channel, limit=None, tz_info=self.tz_name)
        if transcript is None:
            self.logger.warning(f"匯出頻道 {channel.id} 訊息紀錄失敗（回傳空值）。")
            return False

        file = discord.File(io.BytesIO(transcript.encode("utf-8")), filename=f"{channel.name}.html")
        await channel_log_channel.send(file=file)
        return True

    @discord.ui.button(label="確認刪除", style=discord.ButtonStyle.danger)
    async def confirm(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_authorized(interaction):
            return

        if self._handled:
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ 此操作已處理。", ephemeral=True)
            return

        self._handled = True
        self.disable_all_items()
        self.stop()

        try:
            await interaction.response.send_message(f"正在備份頻道 {self.channel.mention} 並準備刪除...", ephemeral=True)
            backed_up = await self.record_channel_message(self.channel)
            if not backed_up:
                await interaction.followup.send(
                    "❌ 頻道聊天紀錄備份失敗或尚未設定有效的紀錄頻道，已中止刪除操作。",
                    ephemeral=True,
                )
                return
            await self.channel.delete(reason=f"Channel deleted by {interaction.user} via ManageCog.")
        except Exception as e:
            self.logger.error(f"Error exporting or deleting channel {self.channel.id}: {e}")
            if interaction.response.is_done():
                await interaction.followup.send("❌ 無法匯出或刪除頻道，請檢查機器人權限。", ephemeral=True)
            else:
                await interaction.response.send_message("❌ 無法匯出或刪除頻道，請檢查機器人權限。", ephemeral=True)

    @discord.ui.button(label="取消", style=discord.ButtonStyle.secondary)
    async def cancel(self, button: discord.ui.Button, interaction: discord.Interaction):
        if not await self._check_authorized(interaction):
            return

        if self._handled:
            if not interaction.response.is_done():
                await interaction.response.send_message("❌ 此操作已處理。", ephemeral=True)
            return

        self._handled = True
        self.disable_all_items()
        self.stop()
        await interaction.response.send_message("已取消刪除頻道。", ephemeral=True)


class ManageCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/manage.py: 管理系統初始化完成")

    @commands.Cog.listener()
    async def on_ready(self):
        self.logger.info("ManageCog 已準備就緒")

    command_group = discord.SlashCommandGroup("delete", "刪除相關指令")

    @command_group.command(name="channel", description="刪除指定頻道")
    @require_module("manage")
    async def delete_channel(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "選擇要刪除的頻道", default=None),  # type: ignore
    ):
        if not await is_operator_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用刪除頻道指令，但沒有權限。")
            return

        target_channel = channel or ctx.channel
        if not isinstance(target_channel, discord.TextChannel) or target_channel.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能刪除此伺服器內的文字頻道。", ephemeral=True)
            return

        if not _has_channel_delete_permission(ctx.author, target_channel):
            await ctx.respond("❌ 你沒有權限查看或管理此頻道。", ephemeral=True)
            return

        cfg: ManageConfig = await asyncio.to_thread(config_store.get_module_config, ctx.guild.id, "manage")  # type: ignore[assignment]
        core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
        log_channel_id = cfg.log_channel_id or core_cfg.channel_log_channel_id

        embed = discord.Embed(
            title="確認刪除頻道",
            description=f"你確定要刪除頻道 {target_channel.mention} 嗎？此操作無法復原。",
            color=discord.Color.red(),
        )
        view = CloseConfirmation(
            bot=self.bot,
            channel=target_channel,
            requester_id=ctx.author.id,
            log_channel_id=log_channel_id,
            tz_name=core_cfg.timezone,
        )

        await ctx.respond(embed=embed, view=view, ephemeral=True)
        self.logger.info(f"⚠️ {ctx.author.name} 嘗試刪除頻道 {target_channel.name} (guild={ctx.guild.id})，等待確認中。")


def setup(bot: commands.Bot):
    bot.add_cog(ManageCog(bot))
