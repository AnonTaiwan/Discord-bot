import asyncio
import inspect
import io
import os
import re
import sys
from datetime import datetime

import chat_exporter
import discord
from discord.ext import commands
from sqlmodel import col, select

from internal import db, utils
from internal.guild_config import (
    config_store,
    is_developer,
    is_operator_async,
    require_module,
    to_guild_local,
    utc_now_naive,
)
from internal.module_schemas import LogConfig
from model.log import CommandLog, record_log

DATE_PATTERN = re.compile(r"\d{8}")


class Log(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.logger = utils.get_logger(__name__)
        self.logger.info("cog/log.py: 日誌系統初始化完成")

    async def record_channel_message(self, channel: discord.TextChannel) -> bool:
        """將指定文字頻道的訊息匯出並傳送至伺服器的頻道紀錄頻道。"""
        guild_id = channel.guild.id
        cfg: LogConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "log")  # type: ignore[assignment]
        core_cfg = await asyncio.to_thread(config_store.get_core_config, guild_id)
        log_channel_id = cfg.channel_log_channel_id or core_cfg.channel_log_channel_id
        if log_channel_id is None:
            self.logger.warning(f"伺服器 {guild_id} 尚未設定頻道紀錄頻道。")
            return False

        channel_log_channel = self.bot.get_channel(log_channel_id)
        if not isinstance(channel_log_channel, discord.TextChannel) or channel_log_channel.guild.id != guild_id:
            self.logger.warning(f"伺服器 {guild_id} 的頻道紀錄頻道 (id={log_channel_id}) 無效或無法存取。")
            return False

        transcript = await chat_exporter.export(channel, limit=None, tz_info=core_cfg.timezone)
        if transcript is None:
            return False

        file = discord.File(io.BytesIO(transcript.encode("utf-8")), filename=f"{channel.name}.html")
        await channel_log_channel.send(file=file)
        return True

    _DEVELOPER_ONLY_COMMANDS = frozenset(
        {
            "say",
            "schedule",
            "log",
            "command-history",
            "halt",
            "restart",
            "toggle-admin-remind",
            "enrich change-status",
            "enrich change-online-remind",
        }
    )

    @commands.Cog.listener()
    async def on_application_command(self, ctx: discord.ApplicationContext):
        guild_id = ctx.guild.id if ctx.guild is not None else None
        if guild_id is not None:
            if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "log"):
                return
            cfg: LogConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "log")  # type: ignore[assignment]
            if not cfg.record_command_logs:
                return

        options = []
        if ctx.selected_options:
            for opt in ctx.selected_options:
                options.append(f"{opt['name']}={opt['value']}")
        opt_str = " ".join(options)
        qualified_name = ctx.command.qualified_name
        command_content = f"/{qualified_name}"
        if opt_str:
            command_content += f" {opt_str}"

        recorded_guild_id = None if qualified_name in self._DEVELOPER_ONLY_COMMANDS else guild_id
        await asyncio.to_thread(
            record_log,
            user_name=ctx.author.name,
            command_content=command_content,
            user_id=ctx.author.id,
            guild_id=recorded_guild_id,
        )

    @commands.Cog.listener()
    async def on_message(self, message: discord.Message):
        if message.author.bot:
            return

        if message.content and message.content.startswith("!") and is_developer(message.author):
            guild_id = message.guild.id if message.guild is not None else None
            if guild_id is not None:
                if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "log"):
                    return
                cfg: LogConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "log")  # type: ignore[assignment]
                if not cfg.record_command_logs:
                    return

            await asyncio.to_thread(
                record_log,
                user_name=message.author.name,
                command_content=message.content,
                user_id=message.author.id,
                guild_id=None,
            )

    async def _can_restart(self, ctx: discord.ApplicationContext) -> bool:
        if is_developer(ctx.author):
            return True
        if ctx.guild is None or not isinstance(ctx.author, discord.Member):
            return False
        guild_id = ctx.guild.id
        member_role_ids = {r.id for r in ctx.author.roles}
        if not await asyncio.to_thread(config_store.is_module_enabled, guild_id, "log"):
            return False
        cfg: LogConfig = await asyncio.to_thread(config_store.get_module_config, guild_id, "log")  # type: ignore[assignment]
        if not cfg.allowed_role_ids:
            return False
        return any(rid in member_role_ids for rid in cfg.allowed_role_ids)

    @discord.slash_command(name="record-channel", description="記錄指定頻道的訊息")
    @require_module("log")
    async def record_channel(
        self,
        ctx: discord.ApplicationContext,
        channel: discord.Option(discord.TextChannel, "選擇要記錄的頻道", default=None),  # type: ignore
    ):
        if not await is_operator_async(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用記錄頻道指令，但沒有權限。")
            return

        target_channel = channel or ctx.channel
        if not isinstance(target_channel, discord.TextChannel) or target_channel.guild.id != ctx.guild.id:
            await ctx.respond("❌ 只能記錄此伺服器內的文字頻道。", ephemeral=True)
            return

        if not (is_developer(ctx.author) or (isinstance(ctx.author, discord.Member) and ctx.author.guild_permissions.administrator)):
            perms = target_channel.permissions_for(ctx.author)
            if not (perms.view_channel and perms.read_message_history):
                await ctx.respond("❌ 你沒有權限查看此頻道或讀取訊息紀錄。", ephemeral=True)
                return

        await ctx.respond(f"正在記錄頻道 {target_channel.mention} 的訊息...", ephemeral=True)
        try:
            ok = await self.record_channel_message(target_channel)
            if ok:
                self.logger.info(f"✅ {ctx.author.name} 使用指令記錄頻道 {target_channel.name} 的訊息。")
                await ctx.followup.send(f"✅ 頻道 {target_channel.mention} 的訊息已記錄完成。", ephemeral=True)
            else:
                await ctx.followup.send("❌ 無法匯出訊息，請確認此伺服器已設定有效的頻道紀錄頻道。", ephemeral=True)
        except Exception as e:
            self.logger.error(f"記錄頻道 {target_channel.id} 時發生錯誤：{e}")
            await ctx.followup.send("❌ 記錄頻道訊息時發生錯誤。", ephemeral=True)

    @discord.slash_command(
        name="log",
        description="查看日誌",
    )
    async def log(
        self,
        ctx: discord.ApplicationContext,
        date: str = discord.Option(default=None, description="你想查詢的日期，例如 20250627"),  # type: ignore
    ):
        if not is_developer(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用日誌指令，但沒有權限。")
            return

        logs_dir = utils.LOGS_DIR.resolve()
        if not logs_dir.is_dir():
            await ctx.respond("日誌目錄不存在。", ephemeral=True)
            return

        if date is None:
            date_str = datetime.now().strftime("%Y%m%d")
        else:
            if not DATE_PATTERN.fullmatch(date):
                await ctx.respond("❌ 日期格式無效，請輸入 8 位數字（例如 `20250627`）。", ephemeral=True)
                return
            date_str = date

        log_filename = (logs_dir / f"bot_{date_str}.log").resolve()
        if not log_filename.is_relative_to(logs_dir):
            await ctx.respond("❌ 無效的日誌路徑。", ephemeral=True)
            return

        if not log_filename.is_file():
            await ctx.respond("當日的日誌檔案不存在。", ephemeral=True)
            return

        await ctx.respond(file=discord.File(log_filename), ephemeral=True)
        self.logger.info(f"日誌檔案 {log_filename} 已發送給 {ctx.author.name}")

    @discord.slash_command(
        name="restart",
        description="重啟機器人",
    )
    async def restart(self, ctx: discord.ApplicationContext):
        if not await self._can_restart(ctx):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            self.logger.warning(f"❌ {ctx.author.name} 嘗試使用重啟指令，但沒有權限。")
            return

        await ctx.respond("🔄 機器人正在重啟...", ephemeral=True)
        self.logger.info(f"🔄 {ctx.author.name} 使用指令重啟機器人")

        request_restart = getattr(self.bot, "request_restart", None)
        if callable(request_restart):
            result = request_restart()
            if inspect.isawaitable(result):
                await result
            return

        await asyncio.sleep(1)
        os.execl(sys.executable, sys.executable, *sys.argv)

    @discord.slash_command(
        name="command-history",
        description="查看指令與任務的執行歷史紀錄",
    )
    async def command_history(
        self,
        ctx: discord.ApplicationContext,
        limit: discord.Option(int, description="顯示筆數 (1-50)", min_value=1, max_value=50, default=10),  # type: ignore
        filter_type: discord.Option(
            str,
            description="篩選紀錄類型",
            choices=["All", "Slash Command", "Text Command", "Background Task"],
            default="All",
        ),  # type: ignore
        user: discord.Option(discord.User, description="篩選特定使用者", default=None, required=False),  # type: ignore
    ):
        if not is_developer(ctx.author):
            await ctx.respond("❌ 你沒有權限使用此指令。", ephemeral=True)
            return

        try:
            await ctx.defer(ephemeral=True)
        except Exception:
            pass

        if ctx.guild is not None:
            core_cfg = await asyncio.to_thread(config_store.get_core_config, ctx.guild.id)
            tz_name = core_cfg.timezone
        else:
            tz_name = "Asia/Taipei"

        target_user_id = user.id if user is not None else None

        def _query_history() -> list[CommandLog]:
            with db.get_read_session() as session:
                sql = select(CommandLog)

                if target_user_id is not None:
                    sql = sql.where(CommandLog.user_id == target_user_id)

                if filter_type == "Slash Command":
                    sql = sql.where(col(CommandLog.command_content).like("/%"))
                elif filter_type == "Text Command":
                    sql = sql.where(col(CommandLog.command_content).like("!%"))
                elif filter_type == "Background Task":
                    sql = sql.where(col(CommandLog.command_content).like("Task:%"))

                sql = sql.order_by(col(CommandLog.id).desc()).limit(limit)
                return list(session.exec(sql).all())

        try:
            results = await asyncio.to_thread(_query_history)

            if not results:
                await ctx.respond("沒有找到任何符合的紀錄。", ephemeral=True)
                return

            embed = discord.Embed(
                title=f"📋 指令與任務執行歷史紀錄 [全域] (最新 {len(results)} 筆)",
                color=discord.Color.blue(),
                timestamp=to_guild_local(utc_now_naive(), tz_name),
            )

            lines = []
            for r in results:
                local_dt = to_guild_local(r.time, tz_name)
                time_str = local_dt.strftime("%m-%d %H:%M:%S")
                user_info = f"**{r.user_name}**"
                if r.user_id:
                    user_info += f" ({r.user_id})"
                lines.append(f"`[{time_str}]` {user_info}: `{r.command_content}`")

            embed.description = "\n".join(lines)
            if len(embed.description) > 4096:
                embed.description = embed.description[:4000] + "\n... (內容過長已截斷)"

            await ctx.respond(embed=embed, ephemeral=True)
        except Exception as e:
            self.logger.error(f"Error querying command history: {e}")
            await ctx.respond("❌ 查詢時發生錯誤。", ephemeral=True)


def setup(bot: commands.Bot):
    bot.add_cog(Log(bot))
